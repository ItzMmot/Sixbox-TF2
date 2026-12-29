"""Run the production Present and Reset hooks against a fake D3D9 device."""
from pathlib import Path
import subprocess
import tempfile
import unittest

HOOK = Path(__file__).resolve().parents[1] / "SixBox/src/Hooks/Direct3DDevice9.cpp"

STUBS = r"""
#include <cassert>
using HRESULT = int;
using HWND = int;
struct RECT {} source, destination;
struct RGNDATA {} dirty;
struct D3DPRESENT_PARAMETERS {} params;
struct IDirect3DDevice9 {
    int status = 0;
    int TestCooperativeLevel() { return status; }
} game, other;
using LPDIRECT3DDEVICE9 = IDirect3DDevice9*;
constexpr int D3D_OK = 0;
#define SUCCEEDED(x) ((x) >= 0)
#define MAKE_HOOK(name, address, result, ...) result name(__VA_ARGS__)
#define DEBUG_RETURN(...)
#define CALL_ORIGINAL original
namespace I { auto DirectXDevice = &game; }
namespace G { bool Unload = false; }
namespace WndProc { HWND hwWindow = 1; }
namespace SDK { void TickCleanScreenshot() {} }
HWND foreground = 1;
bool minimized = false;
HWND GetForegroundWindow() { return foreground; }
bool IsIconic(HWND window) { assert(window == 1); return minimized; }
int frames = 0, presents = 0, invalidations = 0, creates = 0, releases = 0;
namespace F {
    struct {
        bool m_bLoaded = true;
        void Render(IDirect3DDevice9* d) { assert(d == &game); ++frames; }
    } Render;
    struct {
        bool m_bInputReady = true;
        void ReleaseItemIcons() { ++releases; }
    } Menu;
    struct {
        void Hide() {}
        void Release() {}
        void ReleaseDevice() {}
        void ReleaseTextures() {}
        void ReleaseDeviceObjects() {}
    } CaptureOverlay, Aura, Karaoke, MenuBackground, SteamProfileCache;
}
void InvalidateESPIconTextures() {}
void ImGui_ImplDX9_InvalidateDeviceObjects() { ++invalidations; }
void ImGui_ImplDX9_CreateDeviceObjects() { ++creates; }
int original(IDirect3DDevice9* d, const RECT* a, const RECT* b, HWND window, const RGNDATA* r) {
    assert(a == &source && b == &destination && window == 123 && r == &dirty);
    ++presents;
    return d->status;
}
int original(IDirect3DDevice9* d, D3DPRESENT_PARAMETERS* p) {
    assert(p == &params);
    if (d == &game) assert(releases == invalidations && releases > 0);
    return d->status;
}
"""

CASES = r"""
int main() {
    auto present = [](IDirect3DDevice9& device) {
        int before = presents;
        assert(Direct3DDevice9_Present(&device, &source, &destination, 123, &dirty) == device.status);
        assert(presents == before + 1);
    };
    present(game);
    assert(frames == 1);
    foreground = 2;
    present(game);
    assert(!F::Menu.m_bInputReady && frames == 1);
    foreground = 1;
    minimized = true;
    present(game);
    minimized = false;
    game.status = -1;
    present(game);
    assert(Direct3DDevice9_Reset(&game, &params) == -1);
    assert(invalidations == 1 && creates == 0);
    game.status = 0;
    assert(Direct3DDevice9_Reset(&game, &params) == 0);
    assert(Direct3DDevice9_Reset(&other, &params) == 0);
    present(other);
    assert(frames == 1 && creates == 1 && invalidations == 2);
    present(game);
    assert(frames == 2);
}
"""


class DeviceHooksTest(unittest.TestCase):
    def test_focus_and_reset(self):
        code = HOOK.read_text()
        hooks = code[code.index("MAKE_HOOK(Direct3DDevice9_Present"):code.index("LONG __stdcall WndProc")]
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "hooks"
            subprocess.run(["g++", "-std=c++17", "-x", "c++", "-", "-o", exe],
                           input=STUBS + hooks + CASES, text=True, check=True)
            subprocess.run([exe], check=True)


if __name__ == "__main__":
    unittest.main()
