"""Count actual AutoEdgebug movement calls against scripted falls, independent of TF2."""
from pathlib import Path
import subprocess
import tempfile
import unittest

MISC = Path(__file__).resolve().parents[1] / 'SixBox/src/Features/Misc'

STUB = r'''
#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <vector>
using std::abs;
using byte = unsigned char;
constexpr float TICK_INTERVAL=.015f;
constexpr int IN_DUCK=4, PC_EVERYTHING=0, PC_DATA_PACKED=1, PC_DATA_NORMAL=2;
float TICKS_TO_TIME(int i){return i*TICK_INTERVAL;}
int TIME_TO_TICKS(float t){return int(t/TICK_INTERVAL+.5f);}
struct Vector {
    float x=0,y=0,z=0;
    void Normalize2D(){}
    float DistTo2D(Vector){return 0;}
    void Zero(){*this={};}
};
using Vec3=Vector;
using Vector2D=Vector;
struct CUserCmd {Vector viewangles; int buttons=0,command_number=0;float forwardmove=0,sidemove=0;};
struct CTFPlayer {
    Vector velocity;
    CUserCmd* cmd=nullptr;
    int groundAfter=100;
    bool OnSolid(){return velocity.z<=-100-12*groundAfter;}
    Vector m_vecVelocity(){return velocity;}
    Vector m_vecOrigin(){return {};}
    CUserCmd*& m_pCurrentCommand(){return cmd;}
    int m_nTickBase(){return 10;}
    int GetIntermediateDataSize(){return sizeof(Vector);}
    void* GetPredDescMap(){return this;}
    int entindex(){return 1;}
};
struct CPredictionCopy {
    int type; void* dst; int format; void* src; int other;
    void TransferData(const char*,int,void*){*static_cast<Vector*>(dst)=*static_cast<Vector*>(src);}
};
struct CMoveData {float m_flForwardMove=0,m_flSideMove=0;};
namespace I {
    struct Engine {
        int calls=0,allocations=0,edge=0;
        int crouched=0;
        float firstYaw=0;
        CTFPlayer* host=nullptr;
        bool m_bFirstTimePredicted=true,m_bInPrediction=false,m_bEnginePaused=false;
        float frametime=1,curtime=2;
        Vector snapshot;
        void* Alloc(size_t){++allocations;return &snapshot;}
        void Free(void*){--allocations;}
        void SetHost(CTFPlayer* p){host=p;}
        void SetViewAngles(Vector){}
        void SetLocalViewAngles(Vector){}
        void SetupMove(CTFPlayer*,CUserCmd*,Engine*,CMoveData*){}
        void FinishMove(CTFPlayer*,CUserCmd*,CMoveData*){}
        void ProcessMovement(CTFPlayer* p,CMoveData*){
            assert(p==host && p->cmd);
            ++calls;
            if(p->cmd->buttons&IN_DUCK) ++crouched;
            if(!firstYaw) firstYaw=p->cmd->viewangles.y;
            p->velocity.z += calls==edge ? 6 : -12;
        }
    } engine, *Prediction=&engine,*GlobalVars=&engine,*MoveHelper=&engine,
        *GameMovement=&engine,*EngineClient=&engine,*MemAlloc=&engine;
}
struct Option {int Value;};
namespace Vars {
    namespace Misc::Movement {
        Option AutoEdgebug{3},AutoEdgebugTryRandomMove{1},AutoEdgebugTryNegativeDir{1},
            AutoEdgebugStrafeMaxDelta{180},AutoEdgebugStrafeSamples{6};
        enum AutoEdgebugEnum {Legit=1,StrafeSilent=3};
    }
    namespace Colors {struct {struct {int a;} Value;} EdgebugPath;}
    namespace Visuals::Prediction {Option PlayerPath;}
}
namespace Math {
    float NormalizeAngle(float v){return std::remainder(v,360.f);}
    void AngleVectors(Vector,Vector*,Vector*,void*){}
    Vector VectorAngles(Vector){return {};}
}
namespace SDK {float RandomFloat(float,float){return 1;}}
namespace H {struct Cvars {
    Cvars* FindVar(const char*){return this;}
    float GetFloat(){return 800;}
} ConVars;}
namespace G {
    int Attacking=0;
    CUserCmd DummyCmd;
    struct {template<class... A> void emplace_back(A...){} } PathStorage;
}
enum EBStageEnum {Normal,NormalInverted,Random,RandomInverted};
class CMisc {
public:
    void AutoEdgebug(CTFPlayer*,CUserCmd*);
    void ResetEdgebug();
'''

MAIN = r'''
int run(float speed,int samples,int mode,int edge=0,int command=0,int depth=100){
    using namespace Vars::Misc::Movement;
    AutoEdgebugStrafeSamples.Value=samples;
    AutoEdgebug.Value=mode;
    CMisc misc;
    CTFPlayer player;
    player.velocity.z=speed;
    player.groundAfter=depth;
    CUserCmd cmd;
    cmd.command_number=command;
    auto& e=I::engine;
    e={};e.edge=edge;
    misc.AutoEdgebug(&player,&cmd);
    assert(!e.host && !player.cmd && !e.allocations && player.velocity.z==speed);
    assert(e.m_bFirstTimePredicted && !e.m_bInPrediction && e.frametime==1 && e.curtime==2);
    if(edge){
        assert(misc.m_bEdgeBug && (cmd.buttons&IN_DUCK));
        player.velocity.z=10;
        cmd.buttons=0;
        misc.AutoEdgebug(&player,&cmd);
        assert(cmd.buttons&IN_DUCK);
    }
    return e.calls;
}
int main(){
    printf("rise=%d fall=%d legit=%d edge=%d\n",run(100,6,3),run(-100,6,3),run(-100,6,1),run(-100,6,3,2));
    fflush(stdout);
    assert(run(-100,6,0)==0);
    assert(run(100,6,3)==0 && run(0,6,3)==0);
    assert(run(-100,6,1)==32 && run(-100,6,3,2)==3);
    for(int depth: {2,5,10,20,40,60,100}){
        const int calls=run(-100,6,3,0,0,depth);
        assert(calls<=96 && calls==2*I::engine.crouched);
        if(depth==2) assert(calls==42); // All 14 paths still fit near the ground.
    }
    for(int samples=3;samples<=15;++samples)
        for(int command=0;command<60;++command){
            assert(run(-100,samples,3,0,command)==96);
            assert(I::engine.crouched==48);
            float expected=120.f/(samples*samples*samples)*(1+(command/4)%samples);
            assert(abs(I::engine.firstYaw-expected)<.0001f);
        }
}
'''

def fixture(source):
    header = (MISC / 'Misc.h').read_text()
    fields = header[header.index('int m_iEdgeBugTicksLeft'):header.index('bool m_bPeekPlaced')]
    search = source[source.index('void CMisc::AutoEdgebug'):source.index('void CMisc::AutoStrafe')]
    reset = source[source.index('void CMisc::ResetEdgebug'):source.index('void CMisc::Event(')]
    return STUB + fields + '};\n' + search + reset + MAIN

class EdgebugTest(unittest.TestCase):
    def test_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / 'test'
            subprocess.run(['g++','-std=c++20','-x','c++','-','-o',exe],
                           input=fixture((MISC / 'Misc.cpp').read_text()),text=True,check=True)
            subprocess.run([exe],check=True)

if __name__ == '__main__':
    unittest.main()
