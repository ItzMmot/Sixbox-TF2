"""Exercise the real host hooks and teardown against an expiring entity list."""
from pathlib import Path
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "SixBox/src"

STUBS = r"""
#include <atomic>
#include <cassert>
#include <sstream>
bool live = true, disabled = false;
int lookups = 0, restores = 0, detached = 0, stopped = 0;
struct IHandleEntity {} entity;
struct CBaseHandle {
    unsigned m_Index;
    bool IsValid() const { return m_Index != 0xffffffffu; }
    IHandleEntity* Get() const;
};
namespace I {
    struct List {
        IHandleEntity* GetClientEntityFromHandle(unsigned index) {
            assert(live && index == 42);
            ++lookups;
            return &entity;
        }
    } list, *ClientEntityList = &list;
}
namespace G { std::atomic_bool Unload = false; }
namespace SDK { void ShutdownSteamScreenshotHook() { assert(live); } }
struct Registration {
    void Unload() { assert(live); ++detached; }
    void Restore() { Unload(); }
};
namespace H { Registration Events, ConVars; }
namespace U {
    Registration BytePatches;
    struct {
        void Disable() { assert(live); disabled = true; }
        bool Unload() { ++stopped; return true; }
    } Hooks;
}
namespace F {
    struct {
        void Shutdown() { assert(live); }
    } SteamProfileCache;
    struct {
        void Shutdown() { ++stopped; }
    } MenuBackground, Karaoke, ESP, CaptureOverlay, NavEngine;
    struct {
        void RequestUnload() { assert(live); }
        bool IsUnloadComplete() { return true; }
        void WaitIdle(int) { assert(live); }
    } Materials, RenderSync, Aura;
    Registration TelemetryBlocker;
    struct {
        void Unload() { assert(live); ++restores; }
    } SkinChanger;
}
void Sleep(int) { assert(false); }
#define MAKE_HOOK(name, address, result) result name()
#define DEBUG_RETURN(...)
#define CALL_ORIGINAL original
"""

CASES = r"""
void CCore::LogFailText() { assert(false); }
namespace U { CCore Core; }
void original() {
    assert(disabled && G::Unload && !U::Core.m_bUnload);
    assert(detached == 4);
    live = false;
}
"""

MAIN = r"""
int main(int argc, char**) {
    assert(!CBaseHandle{0xffffffffu}.Get() && lookups == 0);
    I::ClientEntityList = nullptr;
    assert(!CBaseHandle{42}.Get());
    I::ClientEntityList = &I::list;
    assert(CBaseHandle{42}.Get() == &entity && lookups == 1);
    if (argc == 2) HostState_Shutdown();
    if (argc == 3) HostState_Restart();
    if (argc > 1) assert(U::Core.m_bUnload && !live);
    U::Core.Unload();
    assert(stopped == 6);
    assert(restores == (argc == 1 ? 1 : 0));
}
"""


class HostShutdownTest(unittest.TestCase):
    def test_manual_exit_and_restart(self):
        interface = (SRC / "SDK/Definitions/Interfaces/IClientEntityList.h").read_text()
        header = (SRC / "Core/Core.h").read_text()
        core = (SRC / "Core/Core.cpp").read_text()
        hooks = (SRC / "Hooks/HostState_Shutdown.cpp").read_text()
        # Stop at the manual-only console/menu cleanup. The host path must have returned.
        code = (STUBS + interface[interface.index("inline IHandleEntity* CBaseHandle::Get"):]
                + header[header.index("class CCore"):header.index("ADD_FEATURE_CUSTOM")]
                + core[core.index("void CCore::BeginHostShutdown"):core.index("if (F::Menu.m_bIsOpen)", core.index("void CCore::Unload"))]
                + "assert(live); }\n" + CASES + hooks[hooks.index("MAKE_HOOK("):] + MAIN)
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "shutdown"
            subprocess.run(["g++", "-std=c++17", "-x", "c++", "-", "-o", exe],
                           input=code, text=True, check=True)
            for args in ([], ["exit"], ["host", "restart"]):
                with self.subTest(args=args):
                    subprocess.run([exe, *args], check=True)


if __name__ == "__main__":
    unittest.main()
