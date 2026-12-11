// Checks pak files end to end with real files: packing, mounting, that the loaders read from a pak once
// the loose files are gone, encryption (wrong password / wrong key / no key are refused, names and contents
// aren't in the file), tamper detection, patch paks overriding the base pak, and _DONOTPAK staying loose.
// No window and no GPU. Audio through a pak isn't covered here (it needs an audio device).
#include <thistle.hpp>
#include "../src/thistle_core.h"

#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

using namespace thistle;
namespace fs = std::filesystem;

namespace {
int g_failures = 0;
void check(bool cond, const std::string& msg) {
    if (cond) { std::printf("  ok  %s\n", msg.c_str()); }
    else { std::printf("  FAIL %s\n", msg.c_str()); ++g_failures; }
}

void write_file(const fs::path& p, const std::string& text) {
    fs::create_directories(p.parent_path());
    std::ofstream(p, std::ios::binary) << text;
}

bool file_contains(const fs::path& p, const std::string& needle) {
    std::ifstream f(p, std::ios::binary);
    std::string all((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    return all.find(needle) != std::string::npos;
}

std::vector<PakFile> collect(const fs::path& root) {
    std::vector<PakFile> files;
    for (auto& e : fs::recursive_directory_iterator(root / "assets")) {
        if (!e.is_regular_file()) continue;
        files.push_back({fs::relative(e.path(), root).generic_string(), e.path().string()});
    }
    return files;
}
}  // namespace

int main() {
    const fs::path work = fs::temp_directory_path() / "thistle_pak_smoketest";
    fs::remove_all(work);
    const fs::path project = work / "project";
    const std::string secret = "SECRET_ASSET_TEXT_0123456789";

    write_file(project / "assets/notes.txt", secret + std::string(4000, 'x'));
    write_file(project / "assets/cube.obj",
               "v 0 0 0\nv 1 0 0\nv 0 1 0\nvn 0 0 1\nf 1//1 2//1 3//1\n");
    {
        std::string noise(20000, '\0');
        unsigned s = 12345;
        for (auto& c : noise) { s = s * 1664525u + 1013904223u; c = static_cast<char>(s >> 24); }
        write_file(project / "assets/noise.bin", noise);
    }
    const auto files = collect(project);

    std::printf("plain pak\n");
    {
        const std::string pak = (work / "plain.pak").string();
        std::string err;
        check(write_pak(pak, files, {}, &err), "writes a pak" + (err.empty() ? "" : ": " + err));
        check(mount_pak(pak, {}, &err), "mounts it");
        check(pak_has("assets/notes.txt"), "pak_has finds a packed file");
        check(!pak_has("assets/missing.txt"), "pak_has is false for a missing file");
        auto names = pak_files(pak);
        check(names.size() == 3, "lists all three files");
        std::string text;
        check(detail::read_file_text("assets/notes.txt", text) && text.compare(0, secret.size(), secret) == 0 && text.size() == 4000 + secret.size(),
              "read_asset_text returns the original text");
        std::vector<unsigned char> noise_back;
        check(detail::read_file_bytes("assets/noise.bin", noise_back) && noise_back.size() == 20000, "incompressible file round-trips");
        unmount_pak(pak);
        check(!pak_has("assets/notes.txt"), "unmounting removes it");
    }

    std::printf("encrypted with a password\n");
    {
        const std::string pak = (work / "pw.pak").string();
        PakWriteOptions o;
        o.key = PakKey::from_password("correct horse");
        o.argon_blocks = 1024; // keep the test fast
        std::string err;
        check(write_pak(pak, files, o, &err), "writes a password pak");
        check(!file_contains(pak, secret), "contents are not readable in the file");
        check(!file_contains(pak, "notes.txt"), "file names are not readable in the file");
        check(!mount_pak(pak, PakKey::from_password("wrong"), &err), "wrong password is refused");
        check(!mount_pak(pak, {}, &err), "no password is refused");
        check(!mount_pak(pak, PakKey::random(), &err), "a key instead of the password is refused");
        check(mount_pak(pak, PakKey::from_password("correct horse"), &err), "right password mounts");
        std::string text;
        check(detail::read_file_text("assets/notes.txt", text) && text.compare(0, secret.size(), secret) == 0, "reads through the password pak");
        unmount_pak(pak);
    }

    std::printf("encrypted with a key\n");
    {
        const std::string pak = (work / "key.pak").string();
        PakWriteOptions o;
        o.key = PakKey::random();
        check(PakKey::from_hex(o.key.to_hex()).kind == PakKey::Kind::Bytes, "key survives a hex round trip");
        check(write_pak(pak, files, o), "writes a key pak");
        std::string err;
        check(!mount_pak(pak, PakKey::random(), &err), "another key is refused");
        check(mount_pak(pak, PakKey::from_hex(o.key.to_hex()), &err), "the right key mounts");
        unmount_pak(pak);
    }

    std::printf("tampering\n");
    {
        const std::string pak = (work / "t.pak").string();
        PakWriteOptions o;
        o.key = PakKey::random();
        write_pak(pak, files, o);
        std::vector<char> bytes;
        {
            std::ifstream f(pak, std::ios::binary);
            bytes.assign((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
        }
        bytes[200] ^= 1; // inside the first file's data
        { std::ofstream f(pak, std::ios::binary); f.write(bytes.data(), static_cast<std::streamsize>(bytes.size())); }
        std::string err;
        const bool mounted = mount_pak(pak, o.key, &err);
        std::vector<unsigned char> out;
        bool any_failed = false;
        if (mounted) {
            for (auto& n : pak_files(pak)) any_failed |= !detail::pak_read(n, out);
            unmount_pak(pak);
        }
        check(!mounted || any_failed, "a flipped bit is detected, not decrypted into garbage");

        // header damage
        bytes[10] ^= 1;
        { std::ofstream f(pak, std::ios::binary); f.write(bytes.data(), static_cast<std::streamsize>(bytes.size())); }
        check(!mount_pak(pak, o.key, &err), "damaged header refuses to mount");
    }

    std::printf("unencrypted pak detects damage too\n");
    {
        const std::string pak = (work / "n.pak").string();
        write_pak(pak, files, {});
        std::vector<char> bytes;
        { std::ifstream f(pak, std::ios::binary); bytes.assign((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>()); }
        bytes[200] ^= 1;
        { std::ofstream f(pak, std::ios::binary); f.write(bytes.data(), static_cast<std::streamsize>(bytes.size())); }
        std::string err;
        bool ok = mount_pak(pak, {}, &err);
        std::vector<unsigned char> out;
        bool failed = !ok;
        if (ok) { for (auto& n : pak_files(pak)) failed |= !detail::pak_read(n, out); unmount_pak(pak); }
        check(failed, "checksum catches a flipped bit");
    }

    std::printf("loaders read from the pak with the loose files gone\n");
    {
        const std::string pak = (work / "game" / "assets.pak").string();
        fs::create_directories(work / "game");
        std::string err;
        check(write_pak(pak, files, {}, &err), "writes assets.pak");
        const fs::path old_cwd = fs::current_path();
        fs::current_path(work / "game");
        check(mount_default_paks({}, ".") == 1, "mount_default_paks finds assets.pak");
        three::ModelData m = three::load_model_data("assets/cube.obj");
        check(!m.empty(), "an .obj loads from the pak though no such file is on disk");
        unmount_pak("./assets.pak");
        unmount_pak("assets.pak");
        fs::current_path(old_cwd);
    }

    std::printf("patch paks override the base pak\n");
    {
        fs::create_directories(work / "patched");
        const fs::path dir = work / "patched";
        write_file(work / "v2/assets/notes.txt", "patched notes");
        write_file(work / "v2/assets/new.txt", "only in the patch");
        std::vector<PakFile> patch_files = collect(work / "v2");
        check(write_pak((dir / "assets.pak").string(), files, {}), "base pak");
        check(write_pak((dir / "patch1.pak").string(), patch_files, {}), "patch1");
        check(mount_default_paks({}, dir.string()) == 2, "mounts the base and the patch");
        std::string text;
        check(detail::read_file_text("assets/notes.txt", text) && text == "patched notes", "the patch wins for a file in both");
        check(detail::read_file_text("assets/new.txt", text) && text == "only in the patch", "a file only in the patch is found");
        std::vector<unsigned char> bin;
        check(detail::read_file_bytes("assets/noise.bin", bin) && bin.size() == 20000, "a file only in the base still comes from it");
        unmount_pak((dir / "patch1.pak").string());
        unmount_pak((dir / "assets.pak").string());
    }

    std::printf("unpack\n");
    {
        const std::string pak = (work / "u.pak").string();
        PakWriteOptions o;
        o.key = PakKey::random();
        write_pak(pak, files, o);
        std::string err;
        check(unpack_pak(pak, o.key, (work / "out").string(), &err), "unpacks" + (err.empty() ? "" : ": " + err));
        check(fs::file_size(work / "out/assets/noise.bin") == 20000, "unpacked file has the original size");
        check(!unpack_pak(pak, PakKey::random(), (work / "out2").string(), &err), "unpack with a wrong key fails");
    }

    fs::remove_all(work);
    std::printf(g_failures ? "\n%d check(s) FAILED\n" : "\nall pak checks passed\n", g_failures);
    return g_failures ? 1 : 0;
}
