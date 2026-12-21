// Fills the font glyph atlas in the middle of a frame, after other text was already queued that frame. The atlas used
// to be reset the moment it filled, which recreated its texture under text still waiting to be drawn: Debug builds
// aborted in sokol ("view no longer alive"), Release dropped that frame's text. The reset now waits for the next
// frame. Run under a display (ctest uses xvfb-run) from the engine's folder, which has the font. A Debug build is the
// one that catches the old bug; a Release build only shows the program still runs.
//
// It also animates a text size by hundredths of a pixel for a while: sizes snap to half pixels, so that must not
// fill the atlas by itself.
#include <thistle.hpp>
#include <string>
using namespace thistle;

int main() {
    App app{{.title = "atlas smoketest", .width = 640, .height = 480}};
    load_font("tools/thistle-editor/editor_assets/inter-regular.ttf");
    int frame = 0;
    app.update([&](Frame f) {
        ++frame;
        f.clear(rgb(0.1f, 0.1f, 0.1f));
        f.text("queued before the atlas fills", {10.0f, 10.0f}, {.size = 24.0f});
        if (frame >= 3 && frame <= 5) {
            // Every size is a new set of glyphs; a 1024x1024 atlas holds only a few dozen of these.
            float y = 40.0f;
            for (int i = 0; i < 120; ++i) {
                f.text("The quick brown fox jumps over the lazy dog 0123456789", {10.0f, y},
                       {.size = 20.0f + static_cast<float>(i + 120 * (frame - 3)) * 0.5f});
                y += 3.0f;
            }
        }
        f.text("queued after it", {10.0f, 440.0f}, {.size = 24.0f});
        if (frame >= 8) {
            // Animated size: 0.01 px steps would be 600 sets of glyphs without the snapping.
            for (int i = 0; i < 60; ++i) {
                f.text("pop 0123456789", {300.0f, 40.0f + 6.0f * static_cast<float>(i)},
                       {.size = 30.0f + 0.01f * static_cast<float>(frame * 60 + i)});
            }
        }
        if (frame >= 60) quit();
    });
    app.run();
    return 0;
}
