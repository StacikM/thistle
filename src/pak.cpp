// Pak files: one archive of a game's assets, compressed and optionally encrypted (XChaCha20-Poly1305, with the
// key either given directly or derived from a password with Argon2id; both from Monocypher). Part of the core
// both libraries build, so a dedicated server can read paks too and the tests need no GPU.
//
// Layout (all integers little-endian):
//   header, 128 bytes:  "THPK" | u32 version=1 | u32 mode | u32 argon_blocks | u32 argon_passes | u32 reserved
//                       | u64 index_offset | u64 index_size | u8 salt[16] | u8 index_nonce[24] | u8 index_mac[16] | pad
//   data:               each file's stored bytes (compressed, then encrypted), one after another
//   index (at index_offset): u32 count, then per file: u16 path_len, path, u64 offset, u64 stored_size, u64 raw_size,
//                       u32 flags (1 = deflated), u8 nonce[24], u8 mac[16]
// mode 0 = not encrypted (the "macs" are BLAKE2b checksums), 1 = encrypted with a given 32-byte key, 2 = with a key
// derived from a password. The index is encrypted too, so file names aren't visible; the header (up to the
// nonce) is its associated data, so changing the header breaks it, and each file's path is the associated data of
// its own bytes, so one file can't be swapped for another.
#include "thistle_core.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <memory>
#include <mutex>
#include <unordered_map>

#include <monocypher.h>
#include <stb_image.h>

// stb_image_write.h defines this (for its PNG writer) without declaring it in the header part.
extern "C" unsigned char* stbi_zlib_compress(unsigned char* data, int data_len, int* out_len, int quality);

#if defined(_WIN32)
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#if defined(_MSC_VER)
#pragma comment(lib, "bcrypt.lib")
#endif
#elif defined(__linux__) && !defined(__ANDROID__)
#include <sys/random.h>
#endif

namespace fs = std::filesystem;

namespace thistle {

// --- keys ------------------------------------------------------------------

namespace {

bool random_bytes(void* out, size_t n) {
#if defined(_WIN32)
    return BCryptGenRandom(nullptr, static_cast<PUCHAR>(out), static_cast<ULONG>(n), BCRYPT_USE_SYSTEM_PREFERRED_RNG) == 0;
#elif defined(__APPLE__)
    arc4random_buf(out, n);
    return true;
#else
    unsigned char* p = static_cast<unsigned char*>(out);
    size_t done = 0;
#if defined(__linux__) && !defined(__ANDROID__)
    while (done < n) {
        const ssize_t got = getrandom(p + done, n - done, 0);
        if (got <= 0) break;
        done += static_cast<size_t>(got);
    }
    if (done == n) return true;
#endif
    std::FILE* f = std::fopen("/dev/urandom", "rb");
    if (!f) return false;
    done = std::fread(p, 1, n, f);
    std::fclose(f);
    return done == n;
#endif
}

} // namespace

PakKey PakKey::from_bytes(const unsigned char (&key)[32]) {
    PakKey k;
    k.kind = Kind::Bytes;
    std::memcpy(k.bytes, key, 32);
    return k;
}

PakKey PakKey::from_hex(const std::string& hex) {
    PakKey k;
    if (hex.size() != 64) return k;
    unsigned char out[32];
    for (size_t i = 0; i < 32; ++i) {
        unsigned v = 0;
        for (size_t j = 0; j < 2; ++j) {
            const char c = hex[i * 2 + j];
            unsigned d;
            if (c >= '0' && c <= '9') d = static_cast<unsigned>(c - '0');
            else if (c >= 'a' && c <= 'f') d = static_cast<unsigned>(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') d = static_cast<unsigned>(c - 'A' + 10);
            else return k;
            v = v * 16 + d;
        }
        out[i] = static_cast<unsigned char>(v);
    }
    return from_bytes(out);
}

PakKey PakKey::from_password(const std::string& password) {
    PakKey k;
    k.kind = Kind::Password;
    k.password = password;
    return k;
}

PakKey PakKey::random() {
    unsigned char b[32];
    if (!random_bytes(b, 32)) return {};
    PakKey k = from_bytes(b);
    crypto_wipe(b, sizeof b);
    return k;
}

std::string PakKey::to_hex() const {
    static const char digits[] = "0123456789abcdef";
    std::string out;
    if (kind != Kind::Bytes) return out;
    for (unsigned char c : bytes) {
        out += digits[c >> 4];
        out += digits[c & 15];
    }
    return out;
}

namespace {

constexpr char kMagic[4] = {'T', 'H', 'P', 'K'};
constexpr uint32_t kVersion = 1;
constexpr size_t kHeaderSize = 128;
constexpr size_t kAdSize = 56; // header bytes before the nonce (magic .. salt): what the index's tag covers
constexpr uint32_t kFlagDeflated = 1;
constexpr uint64_t kMaxFile = 0x7fffffffull; // stb's zlib takes ints
constexpr uint32_t kMaxArgonBlocks = 1u << 20; // 1 GiB: a damaged header can't make a mount allocate more

enum Mode : uint32_t { ModeNone = 0, ModeKey = 1, ModePassword = 2 };

struct Entry {
    uint64_t offset = 0, stored = 0, raw = 0;
    uint32_t flags = 0;
    unsigned char nonce[24] = {};
    unsigned char mac[16] = {};
};

struct Pak {
    std::string path;
    std::string canonical;
    uint32_t mode = ModeNone;
    unsigned char key[32] = {};
    std::unordered_map<std::string, Entry> entries;
    std::ifstream file;
    std::mutex mutex; // the file position is shared
    ~Pak() { crypto_wipe(key, sizeof key); }
};

std::mutex g_mutex;
std::vector<std::shared_ptr<Pak>> g_paks; // in mount order: later ones win

void put16(std::string& s, uint16_t v) { s.push_back(static_cast<char>(v & 255)); s.push_back(static_cast<char>(v >> 8)); }
void put32(std::string& s, uint32_t v) { for (int i = 0; i < 4; ++i) s.push_back(static_cast<char>((v >> (8 * i)) & 255)); }
void put64(std::string& s, uint64_t v) { for (int i = 0; i < 8; ++i) s.push_back(static_cast<char>((v >> (8 * i)) & 255)); }
uint32_t get32(const unsigned char* p) { return static_cast<uint32_t>(p[0]) | (static_cast<uint32_t>(p[1]) << 8) | (static_cast<uint32_t>(p[2]) << 16) | (static_cast<uint32_t>(p[3]) << 24); }
uint64_t get64(const unsigned char* p) { return static_cast<uint64_t>(get32(p)) | (static_cast<uint64_t>(get32(p + 4)) << 32); }

bool fail(std::string* error, const std::string& why) {
    if (error) *error = why;
    return false;
}

std::string normalize(std::string p) {
    std::replace(p.begin(), p.end(), '\\', '/');
    while (p.compare(0, 2, "./") == 0) p.erase(0, 2);
    return p;
}

bool derive_key(const std::string& password, const unsigned char salt[16], uint32_t blocks, uint32_t passes, unsigned char out[32]) {
    if (blocks < 8 || blocks > kMaxArgonBlocks || passes < 1 || passes > 64) return false;
    void* work = std::malloc(static_cast<size_t>(blocks) * 1024);
    if (!work) return false;
    crypto_argon2_config config{CRYPTO_ARGON2_ID, blocks, passes, 1};
    crypto_argon2_inputs inputs{reinterpret_cast<const uint8_t*>(password.data()), salt, static_cast<uint32_t>(password.size()), 16};
    crypto_argon2_extras extras{nullptr, nullptr, 0, 0};
    crypto_argon2(out, 32, work, config, inputs, extras);
    crypto_wipe(work, static_cast<size_t>(blocks) * 1024);
    std::free(work);
    return true;
}

// Stored bytes -> the file's bytes: check/decrypt, then inflate.
bool unseal(const Pak& pak, const std::string& path, const Entry& e, std::vector<unsigned char>& stored, std::vector<unsigned char>& out) {
    if (pak.mode == ModeNone) {
        unsigned char sum[16];
        crypto_blake2b(sum, 16, stored.data(), stored.size());
        if (crypto_verify16(sum, e.mac) != 0) return false;
    } else {
        std::vector<unsigned char> plain(stored.size());
        if (crypto_aead_unlock(plain.data(), e.mac, pak.key, e.nonce, reinterpret_cast<const uint8_t*>(path.data()), path.size(), stored.data(), stored.size()) != 0) return false;
        stored.swap(plain);
    }
    if (e.flags & kFlagDeflated) {
        int len = 0;
        char* raw = stbi_zlib_decode_malloc(reinterpret_cast<const char*>(stored.data()), static_cast<int>(stored.size()), &len);
        if (!raw) return false;
        out.assign(reinterpret_cast<unsigned char*>(raw), reinterpret_cast<unsigned char*>(raw) + len);
        std::free(raw);
        return out.size() == e.raw;
    }
    out.swap(stored);
    return out.size() == e.raw;
}

bool read_entry(Pak& pak, const std::string& path, const Entry& e, std::vector<unsigned char>& out) {
    std::vector<unsigned char> stored(static_cast<size_t>(e.stored));
    {
        std::lock_guard<std::mutex> lock(pak.mutex);
        pak.file.clear();
        pak.file.seekg(static_cast<std::streamoff>(e.offset));
        if (!stored.empty()) pak.file.read(reinterpret_cast<char*>(stored.data()), static_cast<std::streamsize>(stored.size()));
        if (!pak.file) return false;
    }
    return unseal(pak, path, e, stored, out);
}

std::shared_ptr<Pak> open_pak(const std::string& path, const PakKey& key, std::string* error) {
    auto pak = std::make_shared<Pak>();
    pak->path = path;
    std::error_code ec;
    pak->canonical = fs::weakly_canonical(fs::path(path), ec).generic_string();
    pak->file.open(path, std::ios::binary);
    if (!pak->file) { fail(error, "can't open " + path); return nullptr; }
    pak->file.seekg(0, std::ios::end);
    const uint64_t total = static_cast<uint64_t>(pak->file.tellg());
    pak->file.seekg(0);
    unsigned char h[kHeaderSize];
    if (total < kHeaderSize || !pak->file.read(reinterpret_cast<char*>(h), kHeaderSize) || std::memcmp(h, kMagic, 4) != 0) {
        fail(error, path + " is not a pak file");
        return nullptr;
    }
    if (get32(h + 4) != kVersion) { fail(error, path + " was made by a newer Thistle (pak version " + std::to_string(get32(h + 4)) + ")"); return nullptr; }
    pak->mode = get32(h + 8);
    const uint32_t blocks = get32(h + 12), passes = get32(h + 16);
    const uint64_t index_offset = get64(h + 24), index_size = get64(h + 32);
    if (pak->mode > ModePassword || index_offset < kHeaderSize || index_offset > total || index_size > total - index_offset) {
        fail(error, path + " is damaged (its header makes no sense)");
        return nullptr;
    }
    if (pak->mode == ModeKey) {
        if (key.kind == PakKey::Kind::None) { fail(error, path + " is encrypted: it needs a key"); return nullptr; }
        if (key.kind != PakKey::Kind::Bytes) { fail(error, path + " was made with a key, not a password"); return nullptr; }
        std::memcpy(pak->key, key.bytes, 32);
    } else if (pak->mode == ModePassword) {
        if (key.kind == PakKey::Kind::None) { fail(error, path + " is protected by a password"); return nullptr; }
        if (key.kind != PakKey::Kind::Password) { fail(error, path + " was made with a password, not a key"); return nullptr; }
        if (!derive_key(key.password, h + 40, blocks, passes, pak->key)) { fail(error, path + " is damaged (its password settings make no sense)"); return nullptr; }
    }
    std::vector<unsigned char> index(static_cast<size_t>(index_size));
    pak->file.seekg(static_cast<std::streamoff>(index_offset));
    if (index_size && !pak->file.read(reinterpret_cast<char*>(index.data()), static_cast<std::streamsize>(index_size))) {
        fail(error, path + " is damaged (it ends early)");
        return nullptr;
    }
    std::vector<unsigned char> plain(index.size());
    if (pak->mode == ModeNone) {
        unsigned char sum[16];
        crypto_blake2b(sum, 16, index.data(), index.size());
        if (crypto_verify16(sum, h + 80) != 0) { fail(error, path + " is damaged (its checksum doesn't match)"); return nullptr; }
        plain = index;
    } else if (crypto_aead_unlock(plain.data(), h + 80, pak->key, h + 56, h, kAdSize, index.data(), index.size()) != 0) {
        fail(error, pak->mode == ModePassword ? "wrong password for " + path + " (or the file is damaged)" : "wrong key for " + path + " (or the file is damaged)");
        return nullptr;
    }
    const unsigned char* p = plain.data();
    const unsigned char* end = p + plain.size();
    if (end - p < 4) { fail(error, path + " is damaged (its index is cut short)"); return nullptr; }
    const uint32_t count = get32(p);
    p += 4;
    for (uint32_t i = 0; i < count; ++i) {
        if (end - p < 2) { fail(error, path + " is damaged (its index is cut short)"); return nullptr; }
        const size_t len = static_cast<size_t>(p[0]) | (static_cast<size_t>(p[1]) << 8);
        p += 2;
        if (static_cast<size_t>(end - p) < len + 24 + 4 + 24 + 16) { fail(error, path + " is damaged (its index is cut short)"); return nullptr; }
        std::string name(reinterpret_cast<const char*>(p), len);
        p += len;
        Entry e;
        e.offset = get64(p); e.stored = get64(p + 8); e.raw = get64(p + 16); e.flags = get32(p + 24);
        std::memcpy(e.nonce, p + 28, 24);
        std::memcpy(e.mac, p + 52, 16);
        p += 68;
        if (e.offset < kHeaderSize || e.offset > index_offset || e.stored > index_offset - e.offset || e.raw > kMaxFile) {
            fail(error, path + " is damaged (an entry points outside the file)");
            return nullptr;
        }
        pak->entries[std::move(name)] = e;
    }
    return pak;
}

} // namespace

// --- reading ---------------------------------------------------------------

namespace detail {

bool pak_read(const std::string& path, std::vector<unsigned char>& out) {
    std::vector<std::shared_ptr<Pak>> paks;
    {
        std::lock_guard<std::mutex> lock(g_mutex);
        if (g_paks.empty()) return false;
        paks = g_paks;
    }
    const std::string name = normalize(path);
    for (auto it = paks.rbegin(); it != paks.rend(); ++it) {
        auto found = (*it)->entries.find(name);
        if (found == (*it)->entries.end()) continue;
        if (read_entry(**it, name, found->second, out)) return true;
        log_warn("pak: " + name + " in " + (*it)->path + " failed its integrity check, so it can't be used");
        return false;
    }
    return false;
}

} // namespace detail

bool mount_pak(const std::string& path, const PakKey& key, std::string* error) {
    auto pak = open_pak(path, key, error);
    if (!pak) return false;
    std::lock_guard<std::mutex> lock(g_mutex);
    g_paks.erase(std::remove_if(g_paks.begin(), g_paks.end(), [&](const std::shared_ptr<Pak>& p) { return p->canonical == pak->canonical; }), g_paks.end());
    g_paks.push_back(std::move(pak));
    return true;
}

void unmount_pak(const std::string& path) {
    std::error_code ec;
    const std::string canonical = fs::weakly_canonical(fs::path(path), ec).generic_string();
    std::lock_guard<std::mutex> lock(g_mutex);
    g_paks.erase(std::remove_if(g_paks.begin(), g_paks.end(), [&](const std::shared_ptr<Pak>& p) { return p->canonical == canonical; }), g_paks.end());
}

bool pak_mounted(const std::string& path) {
    std::error_code ec;
    const std::string canonical = fs::weakly_canonical(fs::path(path), ec).generic_string();
    std::lock_guard<std::mutex> lock(g_mutex);
    for (const auto& p : g_paks) {
        if (p->canonical == canonical) return true;
    }
    return false;
}

int mount_default_paks(const PakKey& key, const std::string& dir) {
    const fs::path base = dir.empty() ? fs::path(".") : fs::path(dir);
    std::error_code ec;
    std::vector<fs::path> found;
    if (fs::exists(base / "assets.pak", ec)) found.push_back(base / "assets.pak");
    std::vector<fs::path> patches;
    for (auto it = fs::directory_iterator(base, ec); !ec && it != fs::directory_iterator(); it.increment(ec)) {
        const std::string name = it->path().filename().string();
        if (name.size() > 9 && name.compare(0, 5, "patch") == 0 && name.compare(name.size() - 4, 4, ".pak") == 0) patches.push_back(it->path());
    }
    std::sort(patches.begin(), patches.end(), [](const fs::path& a, const fs::path& b) {
        const std::string x = a.filename().string(), y = b.filename().string();
        return x.size() != y.size() ? x.size() < y.size() : x < y; // patch2 before patch10
    });
    found.insert(found.end(), patches.begin(), patches.end());
    int mounted = 0;
    for (const fs::path& p : found) {
        std::string why;
        if (mount_pak(p.string(), key, &why)) ++mounted;
        else log_warn("pak: " + why);
    }
    return mounted;
}

std::vector<std::string> pak_files(const std::string& path) {
    std::error_code ec;
    const std::string canonical = fs::weakly_canonical(fs::path(path), ec).generic_string();
    std::vector<std::string> out;
    std::lock_guard<std::mutex> lock(g_mutex);
    for (const auto& p : g_paks) {
        if (p->canonical != canonical) continue;
        for (const auto& [name, entry] : p->entries) out.push_back(name);
    }
    std::sort(out.begin(), out.end());
    return out;
}

bool pak_has(const std::string& asset_path) {
    const std::string name = normalize(asset_path);
    std::lock_guard<std::mutex> lock(g_mutex);
    for (const auto& p : g_paks) {
        if (p->entries.count(name)) return true;
    }
    return false;
}

// --- writing ---------------------------------------------------------------

bool write_pak(const std::string& out_path, const std::vector<PakFile>& files, const PakWriteOptions& options, std::string* error) {
    if (options.key.kind == PakKey::Kind::Password && options.key.password.empty()) return fail(error, "the password is empty");
    const uint32_t mode = options.key.kind == PakKey::Kind::None ? ModeNone : options.key.kind == PakKey::Kind::Bytes ? ModeKey : ModePassword;
    unsigned char salt[16] = {}, key[32] = {};
    if (mode == ModePassword) {
        if (!random_bytes(salt, 16)) return fail(error, "couldn't get random numbers from the system");
        if (!derive_key(options.key.password, salt, options.argon_blocks, options.argon_passes, key)) return fail(error, "the password settings are out of range");
    } else if (mode == ModeKey) {
        std::memcpy(key, options.key.bytes, 32);
    }
    std::ofstream out(out_path, std::ios::binary | std::ios::trunc);
    if (!out) return fail(error, "can't write " + out_path);
    const std::vector<char> blank(kHeaderSize, 0);
    out.write(blank.data(), kHeaderSize);
    uint64_t at = kHeaderSize;
    std::string index;
    std::vector<std::string> seen;
    put32(index, static_cast<uint32_t>(files.size()));
    for (const PakFile& f : files) {
        const std::string name = normalize(f.path);
        if (name.empty() || name.size() > 65535 || name.find("..") != std::string::npos || name[0] == '/') return fail(error, "'" + f.path + "' isn't a path that can go in a pak");
        seen.push_back(name);
        std::ifstream in(f.source, std::ios::binary);
        if (!in) return fail(error, "can't read " + f.source);
        std::vector<unsigned char> raw((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        if (raw.size() > kMaxFile) return fail(error, f.source + " is bigger than 2 GB, which a pak can't hold");
        std::vector<unsigned char> stored = raw;
        uint32_t flags = 0;
        if (options.compression > 0 && !raw.empty()) {
            int len = 0;
            unsigned char* z = stbi_zlib_compress(raw.data(), static_cast<int>(raw.size()), &len, std::min(options.compression, 9));
            if (z) {
                if (static_cast<size_t>(len) < raw.size()) {
                    stored.assign(z, z + len);
                    flags |= kFlagDeflated;
                }
                std::free(z);
            }
        }
        Entry e;
        e.offset = at;
        e.stored = stored.size();
        e.raw = raw.size();
        e.flags = flags;
        if (mode == ModeNone) {
            crypto_blake2b(e.mac, 16, stored.data(), stored.size());
        } else {
            if (!random_bytes(e.nonce, 24)) return fail(error, "couldn't get random numbers from the system");
            std::vector<unsigned char> sealed(stored.size());
            crypto_aead_lock(sealed.data(), e.mac, key, e.nonce, reinterpret_cast<const uint8_t*>(name.data()), name.size(), stored.data(), stored.size());
            stored.swap(sealed);
        }
        if (!stored.empty()) out.write(reinterpret_cast<const char*>(stored.data()), static_cast<std::streamsize>(stored.size()));
        at += stored.size();
        put16(index, static_cast<uint16_t>(name.size()));
        index += name;
        put64(index, e.offset); put64(index, e.stored); put64(index, e.raw); put32(index, e.flags);
        index.append(reinterpret_cast<const char*>(e.nonce), 24);
        index.append(reinterpret_cast<const char*>(e.mac), 16);
    }
    std::sort(seen.begin(), seen.end());
    if (std::adjacent_find(seen.begin(), seen.end()) != seen.end()) return fail(error, "the same path is in the pak twice: " + *std::adjacent_find(seen.begin(), seen.end()));

    unsigned char h[kHeaderSize] = {};
    std::memcpy(h, kMagic, 4);
    auto set32 = [&](size_t o, uint32_t v) { for (int i = 0; i < 4; ++i) h[o + i] = static_cast<unsigned char>((v >> (8 * i)) & 255); };
    auto set64 = [&](size_t o, uint64_t v) { for (int i = 0; i < 8; ++i) h[o + i] = static_cast<unsigned char>((v >> (8 * i)) & 255); };
    set32(4, kVersion);
    set32(8, mode);
    set32(12, options.argon_blocks);
    set32(16, options.argon_passes);
    set64(24, at);
    set64(32, index.size());
    std::memcpy(h + 40, salt, 16);
    std::vector<unsigned char> sealed(index.size());
    if (mode == ModeNone) {
        crypto_blake2b(h + 80, 16, reinterpret_cast<const uint8_t*>(index.data()), index.size());
        std::memcpy(sealed.data(), index.data(), index.size());
    } else {
        if (!random_bytes(h + 56, 24)) return fail(error, "couldn't get random numbers from the system");
        crypto_aead_lock(sealed.data(), h + 80, key, h + 56, h, kAdSize, reinterpret_cast<const uint8_t*>(index.data()), index.size());
    }
    out.write(reinterpret_cast<const char*>(sealed.data()), static_cast<std::streamsize>(sealed.size()));
    out.seekp(0);
    out.write(reinterpret_cast<const char*>(h), kHeaderSize);
    crypto_wipe(key, sizeof key);
    out.flush();
    if (!out) return fail(error, "writing " + out_path + " failed (disk full?)");
    return true;
}

bool unpack_pak(const std::string& pak_path, const PakKey& key, const std::string& out_dir, std::string* error) {
    auto pak = open_pak(pak_path, key, error);
    if (!pak) return false;
    for (const auto& [name, entry] : pak->entries) {
        std::vector<unsigned char> bytes;
        if (!read_entry(*pak, name, entry, bytes)) return fail(error, name + " failed its integrity check");
        const fs::path target = fs::path(out_dir) / fs::path(name);
        std::error_code ec;
        fs::create_directories(target.parent_path(), ec);
        std::ofstream f(target, std::ios::binary | std::ios::trunc);
        if (!f) return fail(error, "can't write " + target.string());
        if (!bytes.empty()) f.write(reinterpret_cast<const char*>(bytes.data()), static_cast<std::streamsize>(bytes.size()));
    }
    return true;
}

} // namespace thistle
