from pathlib import Path
import os, subprocess
from setuptools import find_packages, setup
from setuptools.command.build_py import build_py
ROOT = Path(__file__).parent.resolve()
class BuildWithReleaseLuau(build_py):
    def run(self):
        super().run()
        src = ROOT / "engines/releaseluau/main.cpp"
        dst = Path(self.build_lib) / "engines/bin/releaseluau"
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O2", "-DNDEBUG", str(src), "-o", str(dst)], check=True, timeout=180)
            dst.chmod(0o755)
        except (OSError, subprocess.SubprocessError) as exc:
            print("WARNING: ReleaseLuau native engine build skipped:", exc)
setup(name="xynx-release-luau", version="1.0.0", packages=find_packages(), cmdclass={"build_py": BuildWithReleaseLuau}, include_package_data=True, package_data={"engines": ["bin/releaseluau"]})
