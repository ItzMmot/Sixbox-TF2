"""Exercise the real account lookup and validity guard with checked netvars."""
from pathlib import Path
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "SixBox/src"


class PlayerAccountTest(unittest.TestCase):
    def test_player_slots(self):
        resource = (SRC / "SDK/Definitions/Main/CPlayerResource.h").read_text()
        players = (SRC / "Features/Players/PlayerUtils.cpp").read_text()
        definitions = (SRC / "SDK/Definitions/Definitions.h").read_text()
        limit = next(line for line in definitions.splitlines()
                     if line.startswith("#define MAX_PLAYERS "))
        valid = resource[resource.index("inline bool IsValid("):
                         resource.index("inline bool IsFakePlayer(")]
        lookup = players[players.index("uint32_t CPlayerlistUtils::GetAccountID("):
                         players.index("int CPlayerlistUtils::GetIndex(")]
        source = limit + r"""
#include <cassert>
#include <cstdint>
#include <initializer_list>
struct Resource {
    bool valid = true, fake = false;
    bool m_bValid(int slot) {
        assert(slot > 0 && slot <= MAX_PLAYERS);
        return valid;
    }
    bool IsFakePlayer(int slot) { assert(m_bValid(slot)); return fake; }
    unsigned m_iAccountID(int slot) { assert(!IsFakePlayer(slot)); return 42; }
""" + valid + r"""
};
namespace H {
    struct { Resource* ptr; Resource* GetResource() { return ptr; } } Entities{};
}
struct CPlayerlistUtils { static uint32_t GetAccountID(int); };
""" + lookup + r"""
int main() {
    auto lookup = CPlayerlistUtils::GetAccountID;
    assert(lookup(1) == 0);
    Resource resource;
    H::Entities.ptr = &resource;
    // The last two values came from the November and December HUD crashes.
    for (int slot : {-1, 0, MAX_PLAYERS + 1, 0x393f9c46, 0x3f800000})
        assert(lookup(slot) == 0);
    assert(lookup(1) == 42 && lookup(MAX_PLAYERS) == 42);
    resource.fake = true;
    assert(lookup(1) == 0);
    resource.valid = false;
    assert(lookup(1) == 0);
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test"
            subprocess.run(["g++", "-std=c++17", "-x", "c++", "-", "-o", exe],
                           input=source, text=True, check=True)
            subprocess.run([exe], check=True)


if __name__ == "__main__":
    unittest.main()
