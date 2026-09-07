"""Native regression against the actual WorkQueue header, without Unreal."""
from pathlib import Path
import resource
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WorkQueueLifetimeTests(unittest.TestCase):
    def test_terminate_during_running_callback(self):
        if not shutil.which('g++'):
            self.skipTest('g++ unavailable')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            core = root / 'SpCore'
            core.mkdir()
            (core/'Assert.h').write_text('#include <cassert>\n#define SP_ASSERT(x) assert(x)\n#define SP_LOG(...) ((void)0)\n')
            (core/'Boost.h').write_text('#include <utility>\n#include <boost/asio.hpp>\n#include <boost/callable_traits.hpp>\n')
            (core/'Config.h').write_text('struct Config { static bool isInitialized(){return false;} template<class T> static T get(const char*){return T{};} };\n')
            source = root/'test.cpp'
            source.write_text('''
#include "SpServices/WorkQueue.h"
#include <thread>
int main() {
  for (int i=0;i<20;++i) {
    WorkQueue queue("test"); queue.initialize();
    std::promise<void> entered, release;
    auto released=release.get_future();
    auto task=queue.scheduleFunc("wait", [&] {entered.set_value(); released.wait();});
    std::thread runner([&] {queue.run();});
    entered.get_future().wait();
    queue.terminate();
    release.set_value();
    runner.join(); task.get();
    queue.initialize();
    auto next=queue.scheduleFunc("reset", [&] {queue.reset(); return 42;});
    queue.run(); assert(next.get()==42); queue.terminate();
  }
}
''')
            executable=root/'test'
            subprocess.run(['g++','-std=c++20','-pthread','-I'+str(root),
                '-I'+str(ROOT/'cpp/unreal_plugins/SpServices/Source'),str(source),
                '-o',str(executable)],check=True,capture_output=True,timeout=30)
            def no_core():
                resource.setrlimit(resource.RLIMIT_CORE,(0,0))
            result=subprocess.run([str(executable)],capture_output=True,timeout=10,preexec_fn=no_core)
            self.assertEqual(result.returncode,0,result.stderr.decode())
