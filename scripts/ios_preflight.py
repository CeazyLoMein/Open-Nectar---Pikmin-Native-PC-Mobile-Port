"""Run before pushing iOS builds. Python 3.10+ and MSVC Build Tools or C++17."""
from pathlib import Path
import os,shutil,subprocess,sys,tempfile
root=Path(__file__).resolve().parents[1]
def run(*cmd,cwd=root,env=None):
    subprocess.run(cmd,cwd=cwd,env=env,check=True)
def main():
    env=os.environ.copy()
    if os.name=='nt' and not shutil.which('cl'):
        vs=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio'
        base=subprocess.check_output([vs/'Installer/vswhere.exe','-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],text=True).strip()
        setup=Path(base)/'VC/Auxiliary/Build/vcvars64.bat'
        for line in subprocess.check_output(f'call "{setup}" >nul && set',shell=True,text=True,errors='replace').splitlines():
            key,sep,val=line.partition('=')
            if key and sep: env[key.upper()]=val
    with tempfile.TemporaryDirectory(prefix='nectar-preflight-') as temp:
        d=Path(temp)
        def check(name,*defines):
            src=d/(name+'.cpp')
            if not src.is_file():
                src=root/'games/pikmin1/pc_port'/src.name
            out=d/(name+('_alt' if defines else '')+('.exe' if os.name=='nt' else ''))
            if os.name=='nt':
                run(shutil.which('cl.exe',path=env.get('PATH')) or 'cl.exe','/nologo','/EHsc','/std:c++17','/utf-8','/D_CRT_SECURE_NO_WARNINGS',*('/D'+x for x in defines),src,'/Fe:'+str(out),env=env,cwd=d)
            else:
                run('c++','-std=c++17',*('-D'+x for x in defines),src,'-o',out,cwd=d)
            run(out,cwd=d)
        for n in ('ios_scene_contract_test','ios_scene_runner_test','pikmin2_adapter_includes'):
            run(sys.executable,'-B','tests/'+n+'.py')
        for n,alt in [('ios_display_layout_test',None),('pikmin2_ios_menus_test','P2_TEST_DESKTOP'),('pikmin2_native_allocator_test','P2_TEST_CONSOLE'),('pikmin1_upstream_safety_test',None)]:
            run(sys.executable,'-B','tests/'+n+'.py',d/(n+'.cpp'))
            check(n)
            if alt:check(n,alt)
        for n in ('pc_throw_arc_test','pc_wall_sides_test','pc_cine_skip_order_test'):
            check(n)
    print('PASS local iOS preflight. Apple compilation, simulator and device testing still required.')
if __name__=='__main__':main()
