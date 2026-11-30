from pathlib import Path
import os, subprocess
from setuptools import find_packages, setup
from setuptools.command.build_py import build_py
ROOT = Path(__file__).parent.resolve()
class BuildWithReleaseLuau(build_py):
    def run(self):
        source = ROOT / "engines" / "releaseluau" / "main.cpp"
        binary = ROOT / "engines" / "bin" / "releaseluau"
        binary.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run([os.environ.get("CXX", "c++"), "-std=c++17", "-O2", "-DNDEBUG",
                            str(source), "-o", str(binary)], check=True, timeout=180)
            binary.chmod(0o755)
        except (OSError, subprocess.SubprocessError) as exc:
            print("WARNING: ReleaseLuau native engine build skipped:", exc)
        super().run()
setup(name="xynx-release-luau", version="1.0.0", packages=find_packages(),
      cmdclass={"build_py": BuildWithReleaseLuau}, include_package_data=True,
      package_data={"engines": ["bin/releaseluau"]})
