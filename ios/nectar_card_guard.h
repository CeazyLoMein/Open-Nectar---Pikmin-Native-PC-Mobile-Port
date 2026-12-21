#pragma once
#include <filesystem>
#include <fstream>
#include <cstring>
#include <cstdio>
#include <cstdint>
#include <string>
#include <atomic>

namespace nectar_card {
namespace fs = std::filesystem;

// Keep complete pre-session card data outside the game's card directory.
// Only one snapshot per launch, never one per sector. A full or read-only
// backup directory must not turn a successful card read into a failed one.
inline bool identical(const fs::path& a, const fs::path& b)
{
    std::ifstream x(a, std::ios::binary), y(b, std::ios::binary);
    if (!x || !y) return false;
    char left[4096], right[4096];
    do {
        x.read(left, sizeof left);
        y.read(right, sizeof right);
        if (x.bad() || y.bad() || x.gcount() != y.gcount()
            || std::memcmp(left, right, size_t(x.gcount()))) return false;
    } while (x && y);
    return x.eof() && y.eof();
}

inline bool snapshot(const fs::path& path, std::uintmax_t expected)
{
    std::error_code ec;
    if (fs::file_size(path, ec) != expected || ec) return false;
    const auto dir = path.parent_path().parent_path() / "backups" / path.parent_path().filename();
    fs::create_directories(dir, ec);
    if (ec) return false;
    const auto slot = [&](int i) { return dir / (path.filename().string() + "." + std::to_string(i)); };
    if (identical(path, slot(1))) return true;
    const auto tmp = slot(0);
    if (!fs::copy_file(path, tmp, fs::copy_options::overwrite_existing, ec) || !identical(path, tmp)) return false;
    // Copy instead of moving the newest known backup until replacement is safe.
    for (int i = 2; i >= 1; --i) {
        if (fs::exists(slot(i), ec)) {
            const auto next = slot(4);
            if (!fs::copy_file(slot(i), next, fs::copy_options::overwrite_existing, ec)) return false;
            fs::rename(next, slot(i+1), ec);
            if (ec) return false;
        }
        if (ec) return false;
    }
    fs::rename(tmp, slot(1), ec);
    return !ec;
}

inline void onRead(const fs::path& path, std::uintmax_t expected)
{
    static std::atomic_flag attempted = ATOMIC_FLAG_INIT;
    if (!attempted.test_and_set() && !snapshot(path, expected))
        std::fprintf(stderr, "Card backup unavailable. Original card retained.\n");
}

// Commit one SDK write with a same-directory rename on iOS. This does not
// make a multi-sector game transaction atomic. The snapshot covers that case.
inline bool write(const fs::path& path, const void* data, int length, int offset)
{
    std::error_code ec;
    const auto tmp = path.parent_path() / (".tmp_" + path.filename().string());
    if (!fs::copy_file(path, tmp, fs::copy_options::overwrite_existing, ec)) return false;
    std::fstream out(tmp, std::ios::binary | std::ios::in | std::ios::out);
    out.seekp(offset);
    out.write(static_cast<const char*>(data), length);
    out.close();
    if (out) {
        fs::rename(tmp, path, ec);
        if (!ec) return true;
    }
    fs::remove(tmp, ec);
    return false;
}
}
