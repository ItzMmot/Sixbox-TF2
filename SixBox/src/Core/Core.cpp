#include "../Features/Visuals/ESP/ESP.h"
#include "Core.h"

#include "../Features/Players/SteamProfileCache.h"
#include "../Features/Misc/TelemetryBlocker/TelemetryBlocker.h"
#include "../Features/Misc/AutoDodge/AutoDodge.h"
#include "../Features/Aimbot/AutoStickyJump/AutoStickyJump.h"

#include "../SDK/SDK.h"
#include "../BytePatches/BytePatches.h"
#include "../Features/Configs/Configs.h"
#include "../Features/ImGui/Menu/Menu.h"
#include "../Features/EnginePrediction/EnginePrediction.h"
#include "../Features/Visuals/Materials/Materials.h"
#ifndef TEXTMODE
#include "../Features/Visuals/SkinChanger/SkinChanger.h"
#endif
#include "../Features/Visuals/Visuals.h"
#include "../Features/Spectate/Spectate.h"
#include "../Features/NavBot/NavEngine.h"
#ifndef TEXTMODE
#include "../Features/ImGui/Overlay/CaptureOverlay.h"
#include "../Features/ImGui/RenderSync.h"
#include "../Features/ImGui/Background/MenuBackground.h"
#include "../Features/Visuals/Aura/Aura.h"
#include "../Features/Visuals/Karaoke/Karaoke.h"
#endif
#include "../SDK/Events/Events.h"
#ifdef TEXTMODE
#include "../Features/Misc/NamedPipe/NamedPipe.h"
#endif
#include "../Utils/Hash/FNV1A.h"

#include <Psapi.h>
#include <TlHelp32.h>

static inline std::string GetProcessName(DWORD dwProcessID)
{
	HANDLE hProcess = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, FALSE, dwProcessID);
	if (!hProcess)
		return "";

	if (char buffer[MAX_PATH]; GetModuleBaseName(hProcess, nullptr, buffer, sizeof(buffer) / sizeof(char)))
	{
		CloseHandle(hProcess);
		return buffer;
	}

	CloseHandle(hProcess);
	return "";
}

static inline bool CheckDXLevel()
{
	auto mat_dxlevel = H::ConVars.FindVar("mat_dxlevel");
	if (mat_dxlevel->GetInt() < 90)
	{
		/*
		const char* sMessage = "You are running with graphics options that 6box does not support. -dxlevel must be at least 90.";
		U::Core.AppendFailText(sMessage);
		F::Menu.ShowDeferredNotification("Graphics Warning", sMessage);
		SDK::Output("SixBox", sMessage, ERROR_COLOR, OUTPUT_CONSOLE | OUTPUT_DEBUG | OUTPUT_TOAST | OUTPUT_MENU);
		return false;
		*/

		const char* sMessage = "You are running with graphics options that 6box does not support. It is recommended for -dxlevel to be at least 90.";
		F::Menu.ShowDeferredNotification("Graphics Warning", sMessage);
		SDK::Output("SixBox", sMessage, WARNING_COLOR, OUTPUT_CONSOLE | OUTPUT_TOAST | OUTPUT_MENU | OUTPUT_DEBUG, ICON_MD_WARNING);
	}

	return true;
}

void CCore::AppendFailText(const char* sMessage)
{
	if (m_ssFailStream.str().empty())
	{
		m_ssFailStream << "Built @ " __DATE__ ", " __TIME__ ", " __CONFIGURATION__ "\n";
		m_ssFailStream << std::format("Time @ {}, {}\n", SDK::GetDate(), SDK::GetTime());
		m_ssFailStream << "\n";
	}

	m_ssFailStream << std::format("{}\n", sMessage);
	OutputDebugStringA(std::format("{}\n", sMessage).c_str());
}

void CCore::LogFailText()
{
	try
	{
		std::ofstream file;
		file.open(F::Configs.m_sConfigPath + "fail_log.txt", std::ios_base::app);
		file << m_ssFailStream.str() + "\n\n\n";
		file.close();

		m_ssFailStream << "\n";
		m_ssFailStream << "Ctrl + C to copy. \n";
		m_ssFailStream << "Logged to 6box\\fail_log.txt. ";
	}
	catch (...) {}
#ifndef TEXTMODE
	SDK::Output("Failed to load", m_ssFailStream.str().c_str(), {}, OUTPUT_DEBUG, nullptr, MB_OK | MB_ICONERROR);
#endif
}

static bool ModulesLoaded(const char*& sPending)
{
#ifndef TEXTMODE
	if (!SDK::GetTeamFortressWindow())
	{
		sPending = "TF2 window";
		return false;
	}
#endif

	static constexpr const char* s_aRequiredModules[] = {
		"client.dll", "engine.dll", "server.dll", "tier0.dll", "vstdlib.dll",
		"vgui2.dll", "vguimatsurface.dll", "materialsystem.dll", "inputsystem.dll",
		"vphysics.dll", "steamclient64.dll"
	};
	for (const char* sModule : s_aRequiredModules)
	{
		if (!GetModuleHandleA(sModule))
		{
			sPending = sModule;
			return false;
		}
	}
	if (!GetModuleHandleA("shaderapidx9.dll") && !GetModuleHandleA("shaderapivk.dll"))
	{
		sPending = "shaderapidx9.dll / shaderapivk.dll";
		return false;
	}

	// Interface initialization reports missing signatures. Only wait for matched globals.
	static const auto uClientMode = U::Memory.FindSignature("client.dll", "48 8B 0D ? ? ? ? 48 8B 10 48 8B 19 48 8B C8 FF 92");
	if (uClientMode && !*reinterpret_cast<void**>(U::Memory.RelToAbs(uClientMode)))
	{
		sPending = "ClientModeShared";
		return false;
	}

	static const auto uRandomStream = U::Memory.FindSignature("client.dll", kUniformRandomStreamSignature);
	if (uRandomStream && !*reinterpret_cast<void**>(U::Memory.RelToAbs(uRandomStream)))
	{
		sPending = "UniformRandomStream";
		return false;
	}

	return true;
}

void CCore::Load()
{
	SDK::CInitTimingScope tTotal("Core.Load total");

	if (m_bUnload = m_bFailed = FNV1A::Hash32(GetProcessName(GetCurrentProcessId()).c_str()) != FNV1A::Hash32Const("tf_win64.exe"))
	{
		AppendFailText("Invalid process");
		return;
	}

#ifdef TEXTMODE
	F::NamedPipe.Initialize();
#endif

	{
		SDK::CInitTimingScope tWait("Core.Load wait modules");
		float flTime = 0.f;
		const char* sPending = nullptr;
		while (!ModulesLoaded(sPending))
		{
			Sleep(500), flTime += 0.5f;
			if (m_bUnload = m_bFailed = flTime >= 60.f)
			{
				AppendFailText(std::format("Failed to load (timed out waiting for {})", sPending).c_str());
				return;
			}
			if (m_bUnload = m_bFailed = U::KeyHandler.Down(VK_F11, true))
			{
				AppendFailText("Cancelled load");
				return;
			}
		}
	}

	{
		SDK::CInitTimingScope tSigs("Core.Load signatures");
		if (m_bUnload = m_bFailed = !U::Signatures.Initialize())
			return;
	}
	{
		SDK::CInitTimingScope tIfaces("Core.Load interfaces");
		if (m_bUnload = m_bFailed = !U::Interfaces.Initialize() || !CheckDXLevel())
			return;
	}

	SDK::Output("init", std::format("mat_dxlevel {}", SDK::GetActiveDXLevel()).c_str(), INFO_COLOR, OUTPUT_CONSOLE | OUTPUT_DEBUG);

	bool bHooksInitialized = false;
	bool bBytePatchesInitialized = false;
	bool bEventsInitialized = false;
	{
		SDK::CInitTimingScope tHooks("Core.Load hooks");
		bHooksInitialized = U::Hooks.Initialize();
	}
	{
		SDK::CInitTimingScope tPatches("Core.Load bytepatches");
		bBytePatchesInitialized = U::BytePatches.Initialize();
	}
	{
		SDK::CInitTimingScope tEvents("Core.Load events");
		bEventsInitialized = H::Events.Initialize();
	}
	if (m_bUnload = m_bFailed2 = !bHooksInitialized || !bBytePatchesInitialized || !bEventsInitialized)
		return;

#ifndef TEXTMODE
	F::Materials.RequestLoad();
#endif
	H::ConVars.Modify(Vars::Misc::Exploits::UnlockCVars.Value);
#ifndef TEXTMODE
	{
		SDK::CInitTimingScope tFonts("Core.Load fonts");
		H::Fonts.Reload();
	}
#endif
	{
        SDK::CInitTimingScope config("Core.Load config");
        F::Configs.LoadStartup();
    }
	F::TelemetryBlocker.Initialize();
	I::EngineClient->ClientCmd_Unrestricted("exec catexec");
	SDK::Output("SixBox", std::format("Loaded (dxlevel {})", SDK::GetActiveDXLevel()).c_str(), INFO_COLOR, OUTPUT_CONSOLE | OUTPUT_TOAST | OUTPUT_MENU | OUTPUT_DEBUG, ICON_MD_INFO);
}

void CCore::Loop()
{
	while (true)
	{
#ifdef TEXTMODE
		if (m_bUnload)
			break;
#else
		const bool bShouldUnload = m_bUnload || (!m_bHostShutdown && U::KeyHandler.Down(VK_F11, true) && SDK::IsGameWindowInFocus());
		if (bShouldUnload)
			break;
#endif 
		Sleep(15);
	}
}

void CCore::BeginHostShutdown()
{
	// Detach while the game still owns its interfaces. Keep the trampoline alive
	// until the host call returns and the worker can finish unloading.
	if (m_bHostShutdown.exchange(true))
		return;

	G::Unload = true;
	U::Hooks.Disable();
	SDK::ShutdownSteamScreenshotHook();
	F::SteamProfileCache.Shutdown();
	H::Events.Unload();
	U::BytePatches.Unload();
	F::TelemetryBlocker.Unload();
	H::ConVars.Restore();
}

void CCore::Unload()
{
	G::Unload = true;
#ifdef TEXTMODE
	m_bFailed2 = !U::Hooks.Unload() || m_bFailed2;
	F::NamedPipe.Shutdown();
#endif
	if (m_bFailed)
	{
		LogFailText();
		return;
	}

	if (!m_bHostShutdown)
	{
		SDK::ShutdownSteamScreenshotHook();
		F::SteamProfileCache.Shutdown();
	}

#ifndef TEXTMODE
	F::MenuBackground.Shutdown();
	if (!m_bHostShutdown)
	{
		F::Materials.RequestUnload();
		for (int i = 0; i < 200 && !m_bHostShutdown && !F::Materials.IsUnloadComplete(); ++i)
			Sleep(10);
		F::RenderSync.WaitIdle(1000);
		F::Aura.WaitIdle(1000);
	}

	m_bFailed2 = !U::Hooks.Unload() || m_bFailed2;
	// Only a manual unload needs to restore live weapon and wearable entities.
	if (!m_bHostShutdown)
		F::SkinChanger.Unload();
	F::Karaoke.Shutdown();
	F::ESP.Shutdown();
	F::CaptureOverlay.Shutdown();
#endif
	F::NavEngine.Shutdown();
	if (m_bHostShutdown)
		return;

	U::BytePatches.Unload();
	H::Events.Unload();
	F::TelemetryBlocker.Unload();

	if (F::Menu.m_bIsOpen)
		I::MatSystemSurface->SetCursorAlwaysVisible(false);
	if (auto pSwayInterp = H::ConVars.FindVar("cl_wpn_sway_interp"))
		pSwayInterp->SetValue(0.f);
	if (auto pSwayScale = H::ConVars.FindVar("cl_wpn_sway_scale"))
		pSwayScale->SetValue(0.f);
	F::Visuals.RestoreWorldModulation();
	if (auto pLocal = H::Entities.GetLocal())
	{
		if (F::Spectate.HasTarget())
		{
			F::Spectate.NetUpdateStart(pLocal);
			I::EngineClient->SetViewAngles(F::Spectate.m_vOldView);
		}
		if (I::Input->CAM_IsThirdPerson())
		{
			I::Input->CAM_ToFirstPerson();
			pLocal->ThirdPersonSwitch();
		}
	}

#ifdef DEBUG_UNI
	F::Visuals.RemoveUni();
#endif
	F::AutoDodge.Unload();
	F::AutoStickyJump.Unload();
	F::EnginePrediction.Unload();
	H::ConVars.Restore();
	if (m_bFailed2)
	{
		LogFailText();
		return;
	}

	SDK::Output("SixBox", "Unloaded", INFO_COLOR, OUTPUT_CONSOLE | OUTPUT_DEBUG);
}
