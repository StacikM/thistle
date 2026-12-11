// A floor with a tall box standing on it, drawn with World::post, for tools/test_ssao.py: with THISTLE_SSAO=1 ambient
// occlusion is on, otherwise off, and the test compares the two pictures. Run it by hand to see it.
#include <thistle.hpp>
#include <cstdlib>
using namespace thistle;
using namespace thistle::three;

int main() {
    App app{{.title = "ssao smoketest", .width = 320, .height = 240}};
    World world;
    world.sun.shadows = false;
    world.post.enabled = true;
    world.post.ssao = std::getenv("THISTLE_SSAO") != nullptr;
    world.post.ssao_radius = 1.0f;
    Camera camera;
    camera.position = {0.0f, 3.0f, 7.0f};
    camera.rotation = quat::euler(-0.3f, 0.0f, 0.0f);
    app.update([&](Frame f) {
        f.clear(rgb(0.1f, 0.1f, 0.1f));
        world.box({0.0f, -0.25f, 0.0f}, {20.0f, 0.5f, 20.0f}, rgb(0.8f, 0.8f, 0.8f));
        world.box({0.0f, 1.0f, -1.0f}, {3.0f, 2.0f, 1.0f}, rgb(0.8f, 0.8f, 0.8f));
        world.render(f, camera);
    });
    app.run();
    return 0;
}
