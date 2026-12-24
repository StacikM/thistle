// A box seen face on and rolled, so its silhouette has slanted edges, drawn with World::post, for tools/test_post.py.
// Environment: THISTLE_AA=1 turns post.antialias on, THISTLE_SCALE=<x> sets post.render_scale, THISTLE_PARTIAL=1
// renders into a rectangle in the middle of the window (the rest is a flat 2D colour the 3D must not touch).
#include <thistle.hpp>
#include <cstdlib>
using namespace thistle;
using namespace thistle::three;

int main() {
    App app{{.title = "post smoketest", .width = 320, .height = 240}};
    World world;
    world.sun.shadows = false;
    world.sky.visible = false; // empty pixels keep the flat 2D colour behind them
    world.post.enabled = true;
    world.post.antialias = std::getenv("THISTLE_AA") != nullptr;
    if (const char* s = std::getenv("THISTLE_SCALE")) world.post.render_scale = static_cast<float>(std::atof(s));
    const bool partial = std::getenv("THISTLE_PARTIAL") != nullptr;
    Camera camera;
    camera.position = {0.0f, 0.0f, 6.0f};
    camera.rotation = quat::euler(0.0f, 0.0f, 0.35f); // rolled: the box's edges slant
    app.update([&](Frame f) {
        f.clear(rgb(0.1f, 0.1f, 0.1f));
        if (partial) f.rect({0.0f, 0.0f}, {320.0f, 240.0f}, rgb(0.0f, 0.0f, 0.6f)); // the part outside the viewport
        world.box({0.0f, 0.0f, 0.0f}, {2.0f, 1.2f, 0.2f}, rgb(0.8f, 0.8f, 0.8f));
        if (partial) world.render(f, camera, Rect{{80.0f, 60.0f}, {160.0f, 120.0f}});
        else world.render(f, camera);
    });
    app.run();
    return 0;
}
