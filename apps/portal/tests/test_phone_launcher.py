import os
from pathlib import Path
import subprocess
import unittest


@unittest.skipUnless(os.name=='nt','Windows cmd launcher regression')
class PhoneLauncherTests(unittest.TestCase):
    def test_actual_cmd_cancel_keeps_diagnostics_without_connecting(self):
        script=Path(__file__).resolve().parents[3]/'scripts/start_iphone_test.cmd'
        result=subprocess.run(['cmd.exe','/d','/c',str(script)],input=b'N\r\n\r\n',
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=15)
        output=result.stdout.decode('utf-8',errors='replace')
        self.assertEqual(result.returncode,0)
        self.assertNotIn('is not recognized',output)
        self.assertIn('没有建立外部连接',output)
        self.assertIn('CareBridge phone test stopped. Exit code: 0',output)
        self.assertIn('This window stays open',output)


if __name__=='__main__':unittest.main()
