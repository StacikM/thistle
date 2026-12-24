cmake_minimum_required(VERSION 3.20)
project(thistle LANGUAGES C CXX)

# Emit compile_commands.json so editors (clangd / VS Code C++ / CLion) get full
# IntelliSense — autocomplete and signatures for the whole thistle API.
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_C_STANDARD 11)

# Debug build: enables the in-app draggable log overlay. Configure a consumer
# project with -DTHISTLE_DEBUG=ON to turn it on.
option(THISTLE_DEBUG "Build with the in-app debug log overlay" OFF)

# Builds only thistle_server, the engine a headless dedicated server links
# (see below): no window, graphics or audio, so it configures and builds on a
# machine without X11/OpenGL development files, like a VPS or a Docker image.
option(THISTLE_SERVER_ONLY "Build only thistle_server, the engine for headless dedicated servers" OFF)

# Gets an assets/ directory next to your executable, on every platform, so
# relative paths like "assets/font.ttf" resolve the same way whether you're
# on macOS, Windows, or Linux. Call once per executable target, after
# add_executable() — see tools/thistle-cli's generated CMakeLists.txt for the
# canonical example. Defined here (not in a consumer project) specifically so
# every project that adds this engine as a subdirectory gets it for free,
# instead of every game hand-rolling its own per-platform bundling logic —
# which is exactly the gap that existed before this: only the Apple half of
# asset-copying had ever been written anywhere in this project's history.
function(thistle_bundle_assets TARGET ASSETS_DIR)
    if(NOT IS_DIRECTORY "${ASSETS_DIR}")
        message(WARNING "thistle_bundle_assets: '${ASSETS_DIR}' is not a directory, skipping")
        return()
    endif()

    get_target_property(_thistle_bundle ${TARGET} MACOSX_BUNDLE)
    if(APPLE AND _thistle_bundle)
        # MACOSX_PACKAGE_LOCATION only takes effect on a bundle target
        # (add_executable(... MACOSX_BUNDLE ...) on macOS, or any iOS app
        # target). A plain program (a dedicated server) gets the copy below.
        # CONFIGURE_DEPENDS: a file added later (a level saved under a new
        # name, a model the editor imported) makes the next build re-run
        # this, instead of the bundle silently missing it until someone
        # reconfigures by hand.
        file(GLOB_RECURSE _thistle_asset_files CONFIGURE_DEPENDS "${ASSETS_DIR}/*")
        foreach(_thistle_asset_file ${_thistle_asset_files})
            file(RELATIVE_PATH _thistle_asset_rel "${ASSETS_DIR}" "${_thistle_asset_file}")
            get_filename_component(_thistle_asset_reldir "${_thistle_asset_rel}" DIRECTORY)
            set_source_files_properties("${_thistle_asset_file}" PROPERTIES
                MACOSX_PACKAGE_LOCATION "Resources/assets/${_thistle_asset_reldir}")
        endforeach()
        target_sources(${TARGET} PRIVATE ${_thistle_asset_files})
    else()
        # Windows/Linux, and plain programs on macOS: copied next to the
        # executable on every build. (A
        # POST_BUILD step only runs when the program is relinked, so a level
        # saved in the editor or a changed texture never reached a game
        # whose code hadn't changed.) Only changed files are copied, on
        # CMake 3.26+.
        if(CMAKE_VERSION VERSION_GREATER_EQUAL 3.26)
            set(_thistle_copy copy_directory_if_different)
        else()
            set(_thistle_copy copy_directory)
        endif()
        add_custom_target(${TARGET}_thistle_assets
            COMMAND ${CMAKE_COMMAND} -E ${_thistle_copy}
                    "${ASSETS_DIR}" "$<TARGET_FILE_DIR:${TARGET}>/assets"
            COMMENT "thistle_bundle_assets: copying assets next to ${TARGET}"
        )
        add_dependencies(${TARGET} ${TARGET}_thistle_assets)
    endif()
endfunction()

# Where a built game's programs end up, tidily: the game in the root of its own folder with its assets/, the
# dedicated server in Server/ (with its own assets/, and the server.json, logs/ and save data it writes there),
# and test programs in Dev/, which is never shipped:
#
#   Builds/Windows/MyGame/   MyGame.exe  assets/  Server/  Dev/
#
# ROLE is GAME, SERVER or DEV. Call it on each program before or after thistle_bundle_assets(), which puts
# assets/ next to wherever the program ends up. THISTLE_STAGE_ROOT overrides the MyGame folder.
function(thistle_stage TARGET ROLE)
    if(NOT ROLE MATCHES "^(GAME|SERVER|DEV)$")
        message(FATAL_ERROR "thistle_stage: ROLE must be GAME, SERVER or DEV, not '${ROLE}'")
    endif()
    if(THISTLE_STAGE_ROOT)
        set(_root "${THISTLE_STAGE_ROOT}")
    else()
        if(WIN32)
            set(_platform "Windows")
        elseif(APPLE)
            set(_platform "macOS")
        else()
            set(_platform "Linux")
        endif()
        set(_root "${CMAKE_SOURCE_DIR}/Builds/${_platform}/${CMAKE_PROJECT_NAME}")
    endif()
    if(ROLE STREQUAL "SERVER")
        set(_dir "${_root}/Server")
    elseif(ROLE STREQUAL "DEV")
        set(_dir "${_root}/Dev")
    else()
        set(_dir "${_root}")
    endif()
    # The per-configuration ones too: a Visual Studio build would otherwise add Debug/ or Release/ below it.
    set_target_properties(${TARGET} PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${_dir}")
    foreach(_config DEBUG RELEASE RELWITHDEBINFO MINSIZEREL)
        set_target_properties(${TARGET} PROPERTIES RUNTIME_OUTPUT_DIRECTORY_${_config} "${_dir}")
    endforeach()
endfunction()

include(FetchContent)

# sokol — windowing + graphics (header-only). Pinned, unlike the other
# header-only deps: the 3D renderer's shaders are pre-compiled by sokol-shdc
# into src/shaders/*.glsl.h, and that generated code has to match the
# sg_shader_desc layout of the exact sokol_gfx.h it's built against. Bump
# this together with SOKOL_TOOLS_COMMIT in tools/shaders/build_shaders.py,
# then rerun that script.
FetchContent_Declare(
    sokol
    GIT_REPOSITORY https://github.com/floooh/sokol.git
    GIT_TAG        2e75443dbd4940b5aa8d76a8e479f8e4b270b9a3
)
# stb — image loading (header-only).
FetchContent_Declare(
    stb
    GIT_REPOSITORY https://github.com/nothings/stb.git
    GIT_TAG        master
)
# miniaudio — audio playback (header-only).
FetchContent_Declare(
    miniaudio
    GIT_REPOSITORY https://github.com/mackron/miniaudio.git
    GIT_TAG        master
)
# fontstash — TTF text rendering (used via sokol_fontstash.h).
FetchContent_Declare(
    fontstash
    GIT_REPOSITORY https://github.com/memononen/fontstash.git
    GIT_TAG        master
)
# Box2D — 2D physics (real CMake library target).
set(BOX2D_BUILD_UNIT_TESTS OFF CACHE BOOL "" FORCE)
set(BOX2D_BUILD_TESTBED OFF CACHE BOOL "" FORCE)
set(BOX2D_BUILD_DOCS OFF CACHE BOOL "" FORCE)
FetchContent_Declare(
    box2d
    GIT_REPOSITORY https://github.com/erincatto/box2d.git
    GIT_TAG        v2.4.1
)
# cgltf — glTF 2.0 / GLB parsing for three::load_model() (header-only).
FetchContent_Declare(
    cgltf
    GIT_REPOSITORY https://github.com/jkuhlmann/cgltf.git
    GIT_TAG        v1.15
)
# Monocypher — the encryption (XChaCha20-Poly1305) and password hashing (Argon2id) behind pak files. One C
# file, public domain / BSD-2. SOURCE_SUBDIR points at a folder with no CMakeLists.txt, so it's only downloaded.
FetchContent_Declare(
    monocypher
    GIT_REPOSITORY https://github.com/LoupVaillant/Monocypher.git
    GIT_TAG        4.0.2
    SOURCE_SUBDIR  src
)
# Jolt Physics — opt-in 3D rigid bodies for three::Physics3D. Off by default
# (it's a big library: a few minutes of extra first build). Turn it on with
# -DTHISTLE_PHYSICS3D=ON, or `thistle enable physics3d` in a CLI project,
# which sets "modules": {"physics3d": true} in thistle.json. Off, Physics3D still
# compiles and links; it just logs that it's disabled and does nothing.
option(THISTLE_PHYSICS3D "Build three::Physics3D on Jolt Physics" OFF)
if(THISTLE_PHYSICS3D AND NOT THISTLE_SERVER_ONLY)
    # Jolt's own defaults that would break or surprise a consumer build:
    # a static MSVC runtime (/MT) that won't link with ours (/MD), LTO,
    # AVX-512 (binaries that crash on many players' CPUs), and its tests/samples.
    set(USE_STATIC_MSVC_RUNTIME_LIBRARY OFF CACHE BOOL "" FORCE)
    set(INTERPROCEDURAL_OPTIMIZATION OFF CACHE BOOL "" FORCE)
    set(USE_AVX512 OFF CACHE BOOL "" FORCE)
    # Jolt's defaults also assume AVX2/FMA (Haswell, 2013+), and its flags
    # for that reach every engine source that links it. Some CPUs still in
    # use (older Pentiums/Celerons, some VMs) lack them, and a game built
    # that way crashes on start there. SSE4.2 runs everywhere that matters;
    # these aren't FORCEd, so -DUSE_AVX2=ON etc. still opts back in.
    set(USE_AVX OFF CACHE BOOL "")
    set(USE_AVX2 OFF CACHE BOOL "")
    set(USE_LZCNT OFF CACHE BOOL "")
    set(USE_TZCNT OFF CACHE BOOL "")
    set(USE_F16C OFF CACHE BOOL "")
    set(USE_FMADD OFF CACHE BOOL "")
    set(ENABLE_INSTALL OFF CACHE BOOL "" FORCE)
    set(TARGET_UNIT_TESTS OFF CACHE BOOL "" FORCE)
    set(TARGET_HELLO_WORLD OFF CACHE BOOL "" FORCE)
    set(TARGET_PERFORMANCE_TEST OFF CACHE BOOL "" FORCE)
    set(TARGET_SAMPLES OFF CACHE BOOL "" FORCE)
    set(TARGET_VIEWER OFF CACHE BOOL "" FORCE)
    set(GENERATE_DEBUG_SYMBOLS OFF CACHE BOOL "" FORCE)
    # Jolt 5.x also builds GPU compute backends (needing the DX12/Vulkan/
    # Metal SDKs), treats every warning as an error on whatever compiler
    # you have, traps floating-point exceptions, and keeps its profiler and
    # debug renderer in release builds. None of that belongs in a game build.
    set(JPH_USE_DX12 OFF CACHE BOOL "" FORCE)
    set(JPH_USE_VK OFF CACHE BOOL "" FORCE)
    set(JPH_USE_MTL OFF CACHE BOOL "" FORCE)
    set(ENABLE_ALL_WARNINGS OFF CACHE BOOL "" FORCE)
    set(OVERRIDE_CXX_FLAGS OFF CACHE BOOL "" FORCE)
    set(FLOATING_POINT_EXCEPTIONS_ENABLED OFF CACHE BOOL "" FORCE)
    set(DEBUG_RENDERER_IN_DEBUG_AND_RELEASE OFF CACHE BOOL "" FORCE)
    set(PROFILER_IN_DEBUG_AND_RELEASE OFF CACHE BOOL "" FORCE)
    set(ENABLE_OBJECT_STREAM OFF CACHE BOOL "" FORCE)
    FetchContent_Declare(
        JoltPhysics
        GIT_REPOSITORY https://github.com/jrouwe/JoltPhysics.git
        GIT_TAG        v5.7.0
        SOURCE_SUBDIR  Build
    )
    FetchContent_MakeAvailable(JoltPhysics)
endif()

# Dear ImGui — opt-in debug windows (thistle::debug_ui_*). Off by default;
# -DTHISTLE_DEBUG_UI=ON, or `thistle enable debug_ui` in a CLI project. The
# pinned sokol's sokol_imgui.h needs ImGui 1.92+ (the texture API changed).
option(THISTLE_DEBUG_UI "Build the Dear ImGui debug UI" OFF)
if(THISTLE_DEBUG_UI AND NOT THISTLE_SERVER_ONLY)
    FetchContent_Declare(
        imgui
        GIT_REPOSITORY https://github.com/ocornut/imgui.git
        GIT_TAG        v1.92.9b
    )
    FetchContent_MakeAvailable(imgui)
endif()

# nlohmann/json (for Tiled .tmj tilemaps) is vendored as a single header in
# third_party/nlohmann/json.hpp — the full repo is huge, so we don't fetch it.
# We only use miniaudio's header (our audio_impl.c holds the implementation), but
# MakeAvailable is the non-deprecated path (FetchContent_Populate is a hard error
# under newer CMake, e.g. via emcmake); its extra targets just build unused.
if(THISTLE_SERVER_ONLY)
    FetchContent_MakeAvailable(stb cgltf monocypher)
else()
    FetchContent_MakeAvailable(sokol stb fontstash box2d miniaudio cgltf monocypher)
endif()

# --- thistle_server: the engine for headless dedicated servers -----------------
# Networking, saves and logs, and the data side of the 3D engine: VoxelWorld
# and VoxelSync, CollisionWorld and CharacterController, Scene3D levels,
# terrain, and models as geometry (their textures load as empty handles).
# No window, graphics, audio, input or 2D physics: calling one of those from
# a server program is a link error. Game code shared by a game and its server
# can check #if THISTLE_SERVER. See docs/dedicated-servers.md.
set(THISTLE_SERVER_SOURCES
    src/log.cpp
    src/collision3d.cpp
    src/save.cpp
    src/net.cpp
    src/headless.cpp
    src/dedicated_server.cpp
    src/server_console.cpp
    src/three_math.cpp
    src/three_mesh.cpp
    src/three_models.cpp
    src/three_occlusion.cpp
    src/three_model.cpp
    src/three_voxel.cpp
    src/three_collision.cpp
    src/three_noise.cpp
    src/three_terrain.cpp
    src/three_net.cpp
    src/three_anim.cpp
    src/three_scene.cpp
    src/cgltf_impl.c
    src/stb_impl.c
    src/pak.cpp
    ${monocypher_SOURCE_DIR}/src/monocypher.c
)
if(THISTLE_SERVER_ONLY)
    add_library(thistle_server STATIC ${THISTLE_SERVER_SOURCES})
else()
    # Built only when something links it (a game's server program), so a game
    # without one doesn't compile these files a second time.
    add_library(thistle_server STATIC EXCLUDE_FROM_ALL ${THISTLE_SERVER_SOURCES})
endif()
target_include_directories(thistle_server
    PUBLIC  ${CMAKE_CURRENT_SOURCE_DIR}/include
            ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    PRIVATE ${stb_SOURCE_DIR}
            ${cgltf_SOURCE_DIR}
            ${monocypher_SOURCE_DIR}/src
)
target_compile_definitions(thistle_server PUBLIC THISTLE_SERVER=1)
find_package(Threads REQUIRED)
target_link_libraries(thistle_server PUBLIC Threads::Threads)
if(WIN32)
    target_link_libraries(thistle_server PRIVATE ws2_32 bcrypt)
endif()

# thistle_pak: the command-line tool `thistle pak` runs (pack, list, verify, unpack). Linked against the
# headless library, so it builds anywhere the server does, with no graphics libraries.
add_executable(thistle_pak EXCLUDE_FROM_ALL tools/thistle-pak/main.cpp)
target_link_libraries(thistle_pak PRIVATE thistle_server)

if(THISTLE_SERVER_ONLY)
    # The headless tests that need nothing but the server library, run
    # against it: proof the server engine works, not only that it builds.
    if(THISTLE_BUILD_SMOKETEST)
        enable_testing()
        foreach(_thistle_test net collision mesh3d character terrain voxelnet animation server pak)
            add_executable(thistle_${_thistle_test}_smoketest examples/${_thistle_test}_smoketest.cpp)
            target_link_libraries(thistle_${_thistle_test}_smoketest PRIVATE thistle_server)
            add_test(NAME ${_thistle_test}_smoketest COMMAND thistle_${_thistle_test}_smoketest)
            set_tests_properties(${_thistle_test}_smoketest PROPERTIES TIMEOUT 60)
        endforeach()
    endif()
    return()
endif()

add_library(thistle STATIC
    src/thistle.cpp
    src/collision3d.cpp
    src/log.cpp
    src/save.cpp
    src/net.cpp
    src/three_math.cpp
    src/three_camera.cpp
    src/three_mesh.cpp
    src/three_render.cpp
    src/screenshot.cpp
    src/three_models.cpp
    src/three_occlusion.cpp
    src/three_model.cpp
    src/three_voxel.cpp
    src/three_collision.cpp
    src/three_particles.cpp
    src/three_noise.cpp
    src/three_terrain.cpp
    src/three_collider.cpp
    src/three_destruction.cpp
    src/three_audio.cpp
    src/three_net.cpp
    src/three_anim.cpp
    src/three_scene.cpp
    src/cgltf_impl.c
    src/sokol_impl.c
    src/stb_impl.c
    src/audio_impl.c
    src/text_impl.c
    src/pak.cpp
    ${monocypher_SOURCE_DIR}/src/monocypher.c
)

target_include_directories(thistle
    # third_party (nlohmann/json) is PUBLIC because the networking API's
    # NetArgs type is nlohmann::json — consumers including thistle.hpp need
    # it on their include path too, not just the engine's own .cpp files.
    PUBLIC  ${CMAKE_CURRENT_SOURCE_DIR}/include
            ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    PRIVATE
        ${sokol_SOURCE_DIR}
        ${sokol_SOURCE_DIR}/util
        ${stb_SOURCE_DIR}
        ${miniaudio_SOURCE_DIR}
        ${fontstash_SOURCE_DIR}/src
        ${cgltf_SOURCE_DIR}
        ${monocypher_SOURCE_DIR}/src
)

target_link_libraries(thistle PUBLIC box2d)

if(THISTLE_DEBUG_UI)
    target_sources(thistle PRIVATE
        src/debug_ui.cpp
        ${imgui_SOURCE_DIR}/imgui.cpp
        ${imgui_SOURCE_DIR}/imgui_draw.cpp
        ${imgui_SOURCE_DIR}/imgui_tables.cpp
        ${imgui_SOURCE_DIR}/imgui_widgets.cpp
        ${imgui_SOURCE_DIR}/imgui_demo.cpp) # ImGui::ShowDemoWindow(): the best reference for what it can do
    # PUBLIC: games #include <imgui.h> themselves.
    target_include_directories(thistle PUBLIC ${imgui_SOURCE_DIR})
    target_compile_definitions(thistle PUBLIC THISTLE_DEBUG_UI=1)
else()
    target_sources(thistle PRIVATE src/debug_ui_off.cpp)
endif()

if(THISTLE_PHYSICS3D)
    target_sources(thistle PRIVATE src/three_physics.cpp)
    target_link_libraries(thistle PRIVATE Jolt)
    # PUBLIC so games can #if THISTLE_PHYSICS3D around physics-only code.
    target_compile_definitions(thistle PUBLIC THISTLE_PHYSICS3D=1)
else()
    target_sources(thistle PRIVATE src/three_physics_off.cpp)
endif()

if(THISTLE_DEBUG)
    target_compile_definitions(thistle PUBLIC THISTLE_DEBUG)
endif()

if(APPLE)
    # sokol's Metal backend must be compiled as Objective-C.
    set_source_files_properties(src/sokol_impl.c PROPERTIES COMPILE_FLAGS "-x objective-c")
    # miniaudio's iOS backend touches AVAudioSession, so compile it as Obj-C too.
    set_source_files_properties(src/audio_impl.c PROPERTIES COMPILE_FLAGS "-x objective-c")
    target_sources(thistle PRIVATE src/ios_support.mm)

    if(CMAKE_SYSTEM_NAME STREQUAL "iOS")
        target_link_libraries(thistle PRIVATE
            "-framework Foundation"
            "-framework UIKit"
            "-framework Metal"
            "-framework MetalKit"
            "-framework QuartzCore"
            "-framework CoreGraphics"
            "-framework AudioToolbox"
            "-framework AVFoundation"
            "-framework GameController"
            "-framework StoreKit"
        )
    else()
        target_link_libraries(thistle PRIVATE
            "-framework Cocoa"
            "-framework QuartzCore"
            "-framework Metal"
            "-framework MetalKit"
            "-framework AudioToolbox"
            "-framework AudioUnit"
            "-framework CoreAudio"
            "-framework CoreFoundation"
            "-framework StoreKit"
            "-framework GameController"
        )
    endif()
elseif(WIN32)
    # sokol's #pragma comment(lib, ...) auto-linking is an MSVC-ism that MinGW's
    # linker doesn't honor, so d3d11/dxgi need to be listed explicitly here (MSVC
    # builds just get them twice, which is harmless).
    target_sources(thistle PRIVATE src/win32_support.cpp)
    target_link_libraries(thistle PRIVATE winhttp d3d11 dxgi ws2_32 dbghelp user32 xinput ole32 shell32 uuid)
elseif(EMSCRIPTEN)
    # sokol uses WebGL2 (SOKOL_GLES3); the executable sets the emcc link flags.
    # Nothing to link into the engine library itself here.
elseif(ANDROID)
    target_sources(thistle PRIVATE src/android_support.cpp)
    target_link_libraries(thistle PRIVATE
        GLESv3 EGL android log OpenSLES
    )
elseif(UNIX)
    target_sources(thistle PRIVATE src/linux_gamepad.cpp)
    find_package(OpenGL REQUIRED)
    target_link_libraries(thistle PRIVATE
        OpenGL::GL X11 Xi Xcursor GL EGL dl m pthread
    )
endif()

# A minimal executable that links the engine into a real program (window +
# one frame of drawing). Off by default — this isn't part of any game, it's
# just how a platform (e.g. Windows) actually gets verified end-to-end,
# since a static library alone doesn't prove an executable can link against it.
option(THISTLE_BUILD_SMOKETEST "Build a tiny example executable for manual platform verification" OFF)
if(THISTLE_BUILD_SMOKETEST)
    add_executable(thistle_smoketest examples/smoketest.cpp)
    target_link_libraries(thistle_smoketest PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_smoketest PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            # WIN32_EXECUTABLE (subsystem:windows) makes link.exe look for
            # WinMain, but SOKOL_NO_ENTRY (sokol_impl.c) means we provide a
            # plain main() ourselves — point the linker at the CRT startup
            # that calls main() instead.
            target_link_options(thistle_smoketest PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # The thistle::three renderer, visually: lit shapes, custom meshes,
    # transparency, 2D before/after 3D, a second viewport. Opens a window
    # and never exits on its own, same as thistle_smoketest above.
    add_executable(thistle_three_smoketest examples/three_smoketest.cpp)
    target_link_libraries(thistle_three_smoketest PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_three_smoketest PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_three_smoketest PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # Point it at .obj/.gltf/.glb files to look at them (and at the loader).
    add_executable(thistle_model_viewer examples/model_viewer.cpp)
    target_link_libraries(thistle_model_viewer PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_model_viewer PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_model_viewer PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # Point/spot lights, fog, sun disc, skybox orientation (see its header).
    add_executable(thistle_lights_smoketest examples/lights_smoketest.cpp)
    target_link_libraries(thistle_lights_smoketest PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_lights_smoketest PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_lights_smoketest PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # A block world from a generated atlas plus a flat-colored statue.
    add_executable(thistle_voxel_demo examples/voxel_demo.cpp)
    target_link_libraries(thistle_voxel_demo PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_voxel_demo PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_voxel_demo PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # World::draw_many(): 10k instanced trees + rocks.
    add_executable(thistle_forest_demo examples/forest_demo.cpp)
    target_link_libraries(thistle_forest_demo PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_forest_demo PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_forest_demo PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # Terrain + noise: a low-poly island you can walk around.
    add_executable(thistle_terrain_demo examples/terrain_demo.cpp)
    target_link_libraries(thistle_terrain_demo PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_terrain_demo PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_terrain_demo PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # Physics3D: crates, barrels and balls to knock over (Jolt builds only —
    # without it there'd be nothing to see).
    if(THISTLE_PHYSICS3D)
        add_executable(thistle_physics_demo examples/physics_demo.cpp)
        target_link_libraries(thistle_physics_demo PRIVATE thistle)
        if(WIN32)
            set_target_properties(thistle_physics_demo PROPERTIES WIN32_EXECUTABLE ON)
            if(MSVC)
                target_link_options(thistle_physics_demo PRIVATE "/ENTRY:mainCRTStartup")
            endif()
        endif()
    endif()

    # VoxelDestruction: a voxel town to blow apart (Jolt builds only).
    if(THISTLE_PHYSICS3D)
        add_executable(thistle_destruction_demo examples/destruction_demo.cpp)
        target_link_libraries(thistle_destruction_demo PRIVATE thistle)
        if(WIN32)
            set_target_properties(thistle_destruction_demo PROPERTIES WIN32_EXECUTABLE ON)
            if(MSVC)
                target_link_options(thistle_destruction_demo PRIVATE "/ENTRY:mainCRTStartup")
            endif()
        endif()
    endif()

    # Skeletal animation: a robot crowd built in code, or any animated glTF.
    add_executable(thistle_animation_demo examples/animation_demo.cpp)
    target_link_libraries(thistle_animation_demo PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_animation_demo PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_animation_demo PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # VoxelSync: a multiplayer block world (a dedicated server + players).
    add_executable(thistle_mp_demo examples/voxel_mp_demo.cpp)
    target_link_libraries(thistle_mp_demo PRIVATE thistle)

    # VoxelWorld streaming: an endless generated block world.
    add_executable(thistle_endless_demo examples/endless_demo.cpp)
    target_link_libraries(thistle_endless_demo PRIVATE thistle)
    if(WIN32)
        set_target_properties(thistle_endless_demo PROPERTIES WIN32_EXECUTABLE ON)
        if(MSVC)
            target_link_options(thistle_endless_demo PRIVATE "/ENTRY:mainCRTStartup")
        endif()
    endif()

    # The `thistle new` templates, compiled the way a new project compiles
    # them ({{name}} filled in, a stand-in version.hpp), so an engine change
    # can't break a template unnoticed. Like the demos, built but not run.
    set(_thistle_tpl_dir "${CMAKE_CURRENT_SOURCE_DIR}/tools/thistle-cli/templates")
    set(_thistle_tpl_gen "${CMAKE_CURRENT_BINARY_DIR}/template_gen")
    set(THISTLE_PROJECT_VERSION "0.0.0")
    configure_file("${_thistle_tpl_dir}/version.hpp.in" "${_thistle_tpl_gen}/version.hpp" @ONLY)
    foreach(_kind blank fps third-person voxel multiplayer)
        if(_kind STREQUAL "blank")
            set(_src "${_thistle_tpl_dir}/main.cpp.in")
        else()
            set(_src "${_thistle_tpl_dir}/${_kind}/main.cpp.in")
        endif()
        string(REPLACE "-" "_" _id "${_kind}")
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_src}")
        file(READ "${_src}" _text)
        string(REPLACE "{{name}}" "template_${_id}" _text "${_text}")
        file(CONFIGURE OUTPUT "${_thistle_tpl_gen}/${_id}.cpp" CONTENT "${_text}" @ONLY)
        # An app bundle on Apple, like the project `thistle new` makes, so
        # CI builds thistle_bundle_assets() both ways.
        if(APPLE)
            add_executable(thistle_template_${_id} MACOSX_BUNDLE "${_thistle_tpl_gen}/${_id}.cpp")
        else()
            add_executable(thistle_template_${_id} "${_thistle_tpl_gen}/${_id}.cpp")
        endif()
        target_include_directories(thistle_template_${_id} PRIVATE "${_thistle_tpl_gen}")
        target_link_libraries(thistle_template_${_id} PRIVATE thistle)
        # Each in its own folder: their assets/ would overwrite each other's
        # (fps and third-person both have assets/scenes/level.scene.json).
        set_target_properties(thistle_template_${_id} PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/templates/${_id}")
        if(EXISTS "${_thistle_tpl_dir}/${_kind}/assets")
            thistle_bundle_assets(thistle_template_${_id} "${_thistle_tpl_dir}/${_kind}/assets")
        endif()
        # The multiplayer template's src/shared.hpp and its dedicated server
        # (on thistle_server, like a project's <name>-server).
        if(EXISTS "${_thistle_tpl_dir}/${_kind}/shared.hpp.in")
            file(READ "${_thistle_tpl_dir}/${_kind}/shared.hpp.in" _text)
            string(REPLACE "{{name}}" "template_${_id}" _text "${_text}")
            file(CONFIGURE OUTPUT "${_thistle_tpl_gen}/${_id}/shared.hpp" CONTENT "${_text}" @ONLY)
            set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_thistle_tpl_dir}/${_kind}/shared.hpp.in")
            target_include_directories(thistle_template_${_id} PRIVATE "${_thistle_tpl_gen}/${_id}")
        endif()
        if(EXISTS "${_thistle_tpl_dir}/${_kind}/server.cpp.in")
            file(READ "${_thistle_tpl_dir}/${_kind}/server.cpp.in" _text)
            string(REPLACE "{{name}}" "template_${_id}" _text "${_text}")
            file(CONFIGURE OUTPUT "${_thistle_tpl_gen}/${_id}/server.cpp" CONTENT "${_text}" @ONLY)
            set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_thistle_tpl_dir}/${_kind}/server.cpp.in")
            add_executable(thistle_template_${_id}_server "${_thistle_tpl_gen}/${_id}/server.cpp")
            target_include_directories(thistle_template_${_id}_server PRIVATE "${_thistle_tpl_gen}" "${_thistle_tpl_gen}/${_id}")
            target_link_libraries(thistle_template_${_id}_server PRIVATE thistle_server)
            set_target_properties(thistle_template_${_id}_server PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/templates/${_id}_server")
            thistle_bundle_assets(thistle_template_${_id}_server "${_thistle_tpl_dir}/${_kind}/assets")
        endif()
    endforeach()

    # A plain console program (no window, no App/Frame) that spins up a real
    # NetServer + NetClient over localhost and checks the results — proof the
    # networking layer actually works, not just compiles. No WIN32_EXECUTABLE
    # fixup needed here since this one never touches sokol_app.
    add_executable(thistle_net_smoketest examples/net_smoketest.cpp)
    target_link_libraries(thistle_net_smoketest PRIVATE thistle)

    # Deliberately crashes one of three ways (segv/abort/throw) to verify the
    # crash handler for real — does a report file actually get written, with
    # the right content. Not registered as a ctest: it's supposed to crash,
    # and a passing "test" here means checking a file afterward, not the
    # process's exit code — see docs/crash-handler.md for how to run it.
    add_executable(thistle_crash_smoketest examples/crash_smoketest.cpp)
    target_link_libraries(thistle_crash_smoketest PRIVATE thistle)

    # Round-trips a Node tree through save_scene()/load_scene() and checks
    # every field survives. Headless like net_smoketest (constructs App for
    # load_texture()'s sake but never calls run()) — no window, no GPU, no
    # sprite assets needed since it never sets a sprite_path.
    add_executable(thistle_scene_smoketest examples/scene_smoketest.cpp)
    target_link_libraries(thistle_scene_smoketest PRIVATE thistle)

    # Checks the 3D collision overlap/intersection math against hand-computed
    # expected results. Even more headless than net_smoketest — pure geometry
    # functions, no App/window/GPU touched at all.
    add_executable(thistle_collision_smoketest examples/collision_smoketest.cpp)
    target_link_libraries(thistle_collision_smoketest PRIVATE thistle)

    # Checks the UI anchor math (Anchor / anchored()) against hand-computed
    # positions. Pure rect math like the collision test: nothing opens.
    add_executable(thistle_anchor_smoketest examples/anchor_smoketest.cpp)
    target_link_libraries(thistle_anchor_smoketest PRIVATE thistle)

    # vec2::length()/normalized()/dot()/distance_to() and Rect::overlaps()/
    # center()/expanded(), against hand-computed results. Pure math.
    add_executable(thistle_math2d_smoketest examples/math2d_smoketest.cpp)
    target_link_libraries(thistle_math2d_smoketest PRIVATE thistle)

    # The 2D physics wrapper with a real simulation: falling, resting, raycasts,
    # sensors, moving platforms, removing bodies. Headless: Physics needs no App.
    add_executable(thistle_physics2d_smoketest examples/physics2d_smoketest.cpp)
    target_link_libraries(thistle_physics2d_smoketest PRIVATE thistle)

    # thistle::three's quat/mat4/Transform against hand-computed results.
    add_executable(thistle_math3d_smoketest examples/math3d_smoketest.cpp)
    target_link_libraries(thistle_math3d_smoketest PRIVATE thistle)

    # Winding/normals/bounds of every built-in 3D shape plus the MeshData
    # helpers — CPU-side geometry only, no GPU.
    add_executable(thistle_mesh3d_smoketest examples/mesh3d_smoketest.cpp)
    target_link_libraries(thistle_mesh3d_smoketest PRIVATE thistle)

    # three::load_model_data() against OBJ/MTL, .gltf and .glb files it
    # writes itself. Headless like scene_smoketest (App constructed, never run).
    add_executable(thistle_model_smoketest examples/model_smoketest.cpp)
    target_link_libraries(thistle_model_smoketest PRIVATE thistle)

    # three::VoxelWorld storage + mesher, CPU only.
    add_executable(thistle_voxel_smoketest examples/voxel_smoketest.cpp)
    target_link_libraries(thistle_voxel_smoketest PRIVATE thistle)

    # Voxel raycast, CollisionWorld, CharacterController simulated at 60 Hz.
    add_executable(thistle_character_smoketest examples/character_smoketest.cpp)
    target_link_libraries(thistle_character_smoketest PRIVATE thistle)

    add_executable(thistle_particles_smoketest examples/particles_smoketest.cpp)
    target_link_libraries(thistle_particles_smoketest PRIVATE thistle)

    add_executable(thistle_terrain_smoketest examples/terrain_smoketest.cpp)
    target_link_libraries(thistle_terrain_smoketest PRIVATE thistle)

    # three::Physics3D simulated headlessly. Built either way: with
    # THISTLE_PHYSICS3D off it checks that the stand-in does nothing, safely.
    add_executable(thistle_physics3d_smoketest examples/physics3d_smoketest.cpp)
    target_link_libraries(thistle_physics3d_smoketest PRIVATE thistle)

    # VoxelDestruction + voxel colliders; like physics3d_smoketest, built
    # either way (without Jolt it checks that carving works and nothing falls).
    add_executable(thistle_destruction_smoketest examples/destruction_smoketest.cpp)
    target_link_libraries(thistle_destruction_smoketest PRIVATE thistle)

    add_executable(thistle_audio3d_smoketest examples/audio3d_smoketest.cpp)
    target_link_libraries(thistle_audio3d_smoketest PRIVATE thistle)

    # VoxelSync + TransformInterpolator over loopback TCP.
    add_executable(thistle_voxelnet_smoketest examples/voxelnet_smoketest.cpp)
    target_link_libraries(thistle_voxelnet_smoketest PRIVATE thistle)

    add_executable(thistle_pak_smoketest examples/pak_smoketest.cpp)
    target_link_libraries(thistle_pak_smoketest PRIVATE thistle)

    # Skeletal animation against a skinned glTF the test writes itself.
    add_executable(thistle_animation_smoketest examples/animation_smoketest.cpp)
    target_link_libraries(thistle_animation_smoketest PRIVATE thistle)

    # three::Scene (the Thistle Editor's level format) + to_euler().
    add_executable(thistle_scene3d_smoketest examples/scene3d_smoketest.cpp)
    target_link_libraries(thistle_scene3d_smoketest PRIVATE thistle)

    # PBR materials, HDR post-processing (bloom), LOD and occlusion culling,
    # on screen. Opens a window; CI builds it but doesn't run it.
    add_executable(thistle_post_demo examples/post_demo.cpp)
    target_link_libraries(thistle_post_demo PRIVATE thistle)

    # Draws a known picture; tools/test_screenshot.py runs it with THISTLE_SCREENSHOT set and reads the PNG back.
    add_executable(thistle_screenshot_smoketest examples/screenshot_smoketest.cpp)
    target_link_libraries(thistle_screenshot_smoketest PRIVATE thistle)

    add_executable(thistle_atlas_smoketest examples/atlas_smoketest.cpp)
    target_link_libraries(thistle_atlas_smoketest PRIVATE thistle)

    # A box on a floor with and without World::post.ssao; tools/test_ssao.py compares the two screenshots.
    add_executable(thistle_ssao_smoketest examples/ssao_smoketest.cpp)
    target_link_libraries(thistle_ssao_smoketest PRIVATE thistle)

    add_executable(thistle_post_smoketest examples/post_smoketest.cpp)
    target_link_libraries(thistle_post_smoketest PRIVATE thistle)

    # Prints a .scene.json as Scene3D loads it; the Unity importer's test uses it.
    add_executable(thistle_scene_dump examples/scene_dump.cpp)
    target_link_libraries(thistle_scene_dump PRIVATE thistle)

    # LOD picking and the CPU occlusion buffer; no GPU.
    add_executable(thistle_lod_occlusion_smoketest examples/lod_occlusion_smoketest.cpp)
    target_link_libraries(thistle_lod_occlusion_smoketest PRIVATE thistle)

    # DedicatedServer, against the headless library (which gets built for
    # it: otherwise only a game's server program makes it build).
    add_executable(thistle_server_smoketest examples/server_smoketest.cpp)
    target_link_libraries(thistle_server_smoketest PRIVATE thistle_server)

    if(ANDROID)
        # NativeActivity only ever loads a shared library, never runs a plain
        # executable's main() (there isn't one) — see THISTLE_MAIN in
        # thistle.hpp. Named "main" to match the android.app.lib_name meta-data
        # convention (libmain.so) used by examples/android/AndroidManifest.xml.
        add_library(thistle_android_smoketest SHARED examples/android_smoketest.cpp)
        target_link_libraries(thistle_android_smoketest PRIVATE thistle)
        set_target_properties(thistle_android_smoketest PROPERTIES OUTPUT_NAME "main")
    endif()

    # net_smoketest and scene_smoketest are both headless and actually exit,
    # so both run as real ctests. thistle_smoketest opens a real window and
    # never quits on its own, so running it via ctest would just hang
    # forever; CI still builds it (catches link/compile regressions like the
    # two Windows ones already found this way) but never executes it.
    enable_testing()
    add_test(NAME net_smoketest COMMAND thistle_net_smoketest)
    set_tests_properties(net_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME scene_smoketest COMMAND thistle_scene_smoketest)
    set_tests_properties(scene_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME lod_occlusion_smoketest COMMAND thistle_lod_occlusion_smoketest)
    set_tests_properties(lod_occlusion_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME collision_smoketest COMMAND thistle_collision_smoketest)
    set_tests_properties(collision_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME anchor_smoketest COMMAND thistle_anchor_smoketest)
    set_tests_properties(anchor_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME math2d_smoketest COMMAND thistle_math2d_smoketest)
    set_tests_properties(math2d_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME physics2d_smoketest COMMAND thistle_physics2d_smoketest)
    set_tests_properties(physics2d_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME math3d_smoketest COMMAND thistle_math3d_smoketest)
    set_tests_properties(math3d_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME mesh3d_smoketest COMMAND thistle_mesh3d_smoketest)
    set_tests_properties(mesh3d_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME model_smoketest COMMAND thistle_model_smoketest)
    set_tests_properties(model_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME voxel_smoketest COMMAND thistle_voxel_smoketest)
    set_tests_properties(voxel_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME character_smoketest COMMAND thistle_character_smoketest)
    set_tests_properties(character_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME particles_smoketest COMMAND thistle_particles_smoketest)
    set_tests_properties(particles_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME terrain_smoketest COMMAND thistle_terrain_smoketest)
    set_tests_properties(terrain_smoketest PROPERTIES TIMEOUT 60)
    add_test(NAME physics3d_smoketest COMMAND thistle_physics3d_smoketest)
    set_tests_properties(physics3d_smoketest PROPERTIES TIMEOUT 60)
    add_test(NAME destruction_smoketest COMMAND thistle_destruction_smoketest)
    set_tests_properties(destruction_smoketest PROPERTIES TIMEOUT 60)
    add_test(NAME audio3d_smoketest COMMAND thistle_audio3d_smoketest)
    set_tests_properties(audio3d_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME pak_smoketest COMMAND thistle_pak_smoketest)
    set_tests_properties(pak_smoketest PROPERTIES TIMEOUT 60)
    add_test(NAME voxelnet_smoketest COMMAND thistle_voxelnet_smoketest)
    set_tests_properties(voxelnet_smoketest PROPERTIES TIMEOUT 60)
    add_test(NAME animation_smoketest COMMAND thistle_animation_smoketest)
    set_tests_properties(animation_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME scene3d_smoketest COMMAND thistle_scene3d_smoketest)
    set_tests_properties(scene3d_smoketest PROPERTIES TIMEOUT 30)
    add_test(NAME server_smoketest COMMAND thistle_server_smoketest)
    set_tests_properties(server_smoketest PROPERTIES TIMEOUT 60)
    # The `thistle` CLI's new/init, which the Thistle Editor's projects screen
    # runs. Python, like the CLI; skipped where there's no Python 3.
    find_package(Python3 COMPONENTS Interpreter QUIET)
    if(Python3_Interpreter_FOUND)
        add_test(NAME cli_smoketest COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/tools/thistle-cli/test_cli.py")
        set_tests_properties(cli_smoketest PROPERTIES TIMEOUT 60)
        find_program(THISTLE_CARGO cargo)
        if(THISTLE_CARGO)
            # The Rust importer (tools/thistle-import), built by the test itself, held to the same checks as the Python one.
            add_test(NAME unity_import_rust_smoketest COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/tools/thistle-cli/test_unity_import.py" "$<TARGET_FILE:thistle_scene_dump>" --rust)
            set_tests_properties(unity_import_rust_smoketest PROPERTIES TIMEOUT 900)
        endif()
        if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
            find_program(THISTLE_XVFB_RUN xvfb-run)
            if(THISTLE_XVFB_RUN)
                # THISTLE_SCREENSHOT end to end, on a virtual display with software OpenGL. Not registered on Windows
                # or macOS: a runner's desktop isn't a given there, and the Windows read-back is checked by hand.
                add_test(NAME screenshot_smoketest COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/tools/test_screenshot.py" "$<TARGET_FILE:thistle_screenshot_smoketest>")
                set_tests_properties(screenshot_smoketest PROPERTIES TIMEOUT 120)
                # Fills the glyph atlas mid-frame (see the file); xvfb-run because it opens a window.
                add_test(NAME atlas_smoketest COMMAND ${THISTLE_XVFB_RUN} -a "$<TARGET_FILE:thistle_atlas_smoketest>")
                set_tests_properties(atlas_smoketest PROPERTIES TIMEOUT 120 WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
                add_test(NAME post_smoketest COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/tools/test_post.py" "$<TARGET_FILE:thistle_post_smoketest>")
                set_tests_properties(post_smoketest PROPERTIES TIMEOUT 300)
                add_test(NAME ssao_smoketest COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/tools/test_ssao.py" "$<TARGET_FILE:thistle_ssao_smoketest>")
                set_tests_properties(ssao_smoketest PROPERTIES TIMEOUT 180)
            endif()
        endif()
        add_test(NAME unity_import_smoketest COMMAND ${Python3_EXECUTABLE} "${CMAKE_CURRENT_SOURCE_DIR}/tools/thistle-cli/test_unity_import.py" "$<TARGET_FILE:thistle_scene_dump>")
        set_tests_properties(unity_import_smoketest PROPERTIES TIMEOUT 60)
    endif()
endif()

# Compiles every program the docs show (docs/examples/<folder>/<name>.cpp, one
# executable each, named doc_<folder>_<name>). A doc whose code doesn't build is
# worse than no doc, so this is how they're kept honest; tools/check-doc-examples.py
# checks that the code shown in the .md files is the code in these files.
# They open windows, so CI would only build them, not run them.
option(THISTLE_BUILD_DOC_EXAMPLES "Build the example programs shown in docs/" OFF)
if(THISTLE_BUILD_DOC_EXAMPLES)
    file(GLOB THISTLE_DOC_EXAMPLE_SOURCES CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/docs/examples/*/*.cpp")
    list(FILTER THISTLE_DOC_EXAMPLE_SOURCES EXCLUDE REGEX "/docs/examples/tests/")
    set(THISTLE_DOC_EXAMPLE_TARGETS "")
    foreach(src IN LISTS THISTLE_DOC_EXAMPLE_SOURCES)
        get_filename_component(example_name "${src}" NAME_WE)
        get_filename_component(example_dir "${src}" DIRECTORY)
        get_filename_component(example_group "${example_dir}" NAME)
        set(target "doc_${example_group}_${example_name}")
        add_executable(${target} "${src}")
        target_link_libraries(${target} PRIVATE thistle)
        thistle_bundle_assets(${target} "${CMAKE_CURRENT_SOURCE_DIR}/docs/examples/assets")
        list(APPEND THISTLE_DOC_EXAMPLE_TARGETS ${target})
    endforeach()
    add_custom_target(doc_examples DEPENDS ${THISTLE_DOC_EXAMPLE_TARGETS})

    # docs/examples/tests/*.cpp include an example with its main() renamed and
    # assert on the plain functions inside it (tile collision, push-out, ...),
    # so what the docs teach is checked by more than "it compiled". Headless.
    enable_testing()
    file(GLOB THISTLE_DOC_TEST_SOURCES CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/docs/examples/tests/*.cpp")
    foreach(src IN LISTS THISTLE_DOC_TEST_SOURCES)
        get_filename_component(test_name "${src}" NAME_WE)
        add_executable(${test_name} "${src}")
        target_link_libraries(${test_name} PRIVATE thistle)
        add_test(NAME ${test_name} COMMAND ${test_name})
        set_tests_properties(${test_name} PROPERTIES TIMEOUT 30)
        add_dependencies(doc_examples ${test_name})
    endforeach()
endif()
