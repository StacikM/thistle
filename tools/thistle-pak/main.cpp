// thistle_pak: packs, lists, verifies and unpacks Thistle pak files. `thistle pak` (the CLI) drives it.
#include <thistle.hpp>

#include "../../src/thistle_core.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

struct Args {
    std::string command, target, root = ".", dir = "assets", out;
    std::string password, key_hex, key_file;
    bool none = false;
    int level = 8;
    unsigned argon_blocks = 0, argon_passes = 0;
};

int usage() {
    std::fprintf(stderr,
        "usage:\n"
        "  thistle_pak pack   --out FILE [--root DIR] [--dir assets] [key] [--level N]\n"
        "  thistle_pak list   FILE [key]\n"
        "  thistle_pak verify FILE [key]\n"
        "  thistle_pak unpack FILE --out DIR [key]\n"
        "key: --password P | --password-env NAME | --key HEX | --key-file FILE | --none\n");
    return 2;
}

bool parse(int argc, char** argv, Args& a) {
    if (argc < 2) return false;
    a.command = argv[1];
    for (int i = 2; i < argc; ++i) {
        std::string s = argv[i];
        auto value = [&](std::string& dst) {
            if (i + 1 >= argc) return false;
            dst = argv[++i];
            return true;
        };
        std::string tmp;
        if (s == "--out") { if (!value(a.out)) return false; }
        else if (s == "--root") { if (!value(a.root)) return false; }
        else if (s == "--dir") { if (!value(a.dir)) return false; }
        else if (s == "--password") { if (!value(a.password)) return false; }
        else if (s == "--password-env") {
            if (!value(tmp)) return false;
            const char* v = std::getenv(tmp.c_str());
            if (!v || !*v) { std::fprintf(stderr, "environment variable %s is not set\n", tmp.c_str()); return false; }
            a.password = v;
        }
        else if (s == "--key") { if (!value(a.key_hex)) return false; }
        else if (s == "--key-file") { if (!value(a.key_file)) return false; }
        else if (s == "--none") a.none = true;
        else if (s == "--level") { if (!value(tmp)) return false; a.level = std::atoi(tmp.c_str()); }
        else if (s == "--argon-blocks") { if (!value(tmp)) return false; a.argon_blocks = (unsigned)std::atoi(tmp.c_str()); }
        else if (s == "--argon-passes") { if (!value(tmp)) return false; a.argon_passes = (unsigned)std::atoi(tmp.c_str()); }
        else if (!s.empty() && s[0] == '-') { std::fprintf(stderr, "unknown option %s\n", s.c_str()); return false; }
        else if (a.target.empty()) a.target = s;
        else return false;
    }
    return true;
}

bool make_key(const Args& a, thistle::PakKey& key) {
    int given = (a.none ? 1 : 0) + (a.password.empty() ? 0 : 1) + (a.key_hex.empty() ? 0 : 1) + (a.key_file.empty() ? 0 : 1);
    if (given > 1) { std::fprintf(stderr, "give only one of --password, --key, --key-file, --none\n"); return false; }
    if (!a.password.empty()) { key = thistle::PakKey::from_password(a.password); return true; }
    std::string hex = a.key_hex;
    if (!a.key_file.empty()) {
        std::ifstream f(a.key_file);
        if (!f) { std::fprintf(stderr, "can't read key file %s\n", a.key_file.c_str()); return false; }
        std::stringstream ss;
        ss << f.rdbuf();
        hex = ss.str();
        while (!hex.empty() && std::isspace((unsigned char)hex.back())) hex.pop_back();
    }
    if (!hex.empty()) {
        key = thistle::PakKey::from_hex(hex);
        if (key.kind == thistle::PakKey::Kind::None) { std::fprintf(stderr, "the key must be 64 hex digits\n"); return false; }
    }
    return true;
}

bool do_not_pak(const fs::path& p) {
    std::string stem = p.stem().string();
    static const std::string tag = "_DONOTPAK";
    return stem.size() >= tag.size() && stem.compare(stem.size() - tag.size(), tag.size(), tag) == 0;
}

int pack(const Args& a, const thistle::PakKey& key) {
    if (a.out.empty()) return usage();
    fs::path base = fs::path(a.root);
    fs::path assets = base / a.dir;
    if (!fs::is_directory(assets)) { std::fprintf(stderr, "no folder %s\n", assets.string().c_str()); return 1; }
    std::vector<thistle::PakFile> files;
    int loose = 0;
    for (auto& e : fs::recursive_directory_iterator(assets)) {
        if (!e.is_regular_file()) continue;
        if (do_not_pak(e.path())) { ++loose; continue; }
        files.push_back({fs::relative(e.path(), base).generic_string(), e.path().string()});
    }
    std::sort(files.begin(), files.end(), [](auto& x, auto& y) { return x.path < y.path; });
    thistle::PakWriteOptions o;
    o.key = key;
    o.compression = a.level;
    if (a.argon_blocks) o.argon_blocks = a.argon_blocks;
    if (a.argon_passes) o.argon_passes = a.argon_passes;
    std::string err;
    if (!thistle::write_pak(a.out, files, o, &err)) { std::fprintf(stderr, "pack failed: %s\n", err.c_str()); return 1; }
    std::uintmax_t size = fs::file_size(a.out);
    const char* how = key.kind == thistle::PakKey::Kind::None ? "not encrypted"
                      : key.kind == thistle::PakKey::Kind::Password ? "password" : "key";
    std::printf("packed %zu files into %s (%ju bytes, %s); %d _DONOTPAK file(s) left loose\n", files.size(), a.out.c_str(),
                size, how, loose);
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    Args a;
    if (!parse(argc, argv, a)) return usage();
    thistle::PakKey key;
    if (!make_key(a, key)) return 2;
    if (a.command == "pack") return pack(a, key);
    if (a.target.empty()) return usage();
    std::string err;
    if (a.command == "list" || a.command == "verify") {
        if (!thistle::mount_pak(a.target, key, &err)) { std::fprintf(stderr, "%s\n", err.c_str()); return 1; }
        auto names = thistle::pak_files(a.target);
        int bad = 0;
        for (auto& n : names) {
            if (a.command == "list") { std::printf("%s\n", n.c_str()); continue; }
            std::vector<unsigned char> data;
            if (!thistle::detail::pak_read(n, data)) { std::printf("FAILED %s\n", n.c_str()); ++bad; }
        }
        if (a.command == "verify") std::printf("%zu files checked, %d failed\n", names.size(), bad);
        return bad ? 1 : 0;
    }
    if (a.command == "unpack") {
        if (a.out.empty()) return usage();
        if (!thistle::unpack_pak(a.target, key, a.out, &err)) { std::fprintf(stderr, "%s\n", err.c_str()); return 1; }
        std::printf("unpacked to %s\n", a.out.c_str());
        return 0;
    }
    return usage();
}
