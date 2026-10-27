import tempfile
import unittest
from pathlib import Path

import manage
from release import copy_tree, sha, verify


class ReleaseTests(unittest.TestCase):
    def test_manifest_detects_change_and_extra_file(self):
        with tempfile.TemporaryDirectory(dir=manage.V0/'runtime') as name:
            root=Path(name); file=root/'sample.txt';file.write_text('synthetic',encoding='utf-8')
            manage.write_json(root/'delivery-manifest.json',{'kind':'test','files':[{'path':'sample.txt','sha256':sha(file)}]})
            self.assertEqual(verify(root)['verified_files'],1)
            file.write_text('changed',encoding='utf-8')
            with self.assertRaises(ValueError):verify(root)
            file.write_text('synthetic',encoding='utf-8')
            (root/'extra.txt').write_text('extra',encoding='utf-8')
            with self.assertRaises(ValueError):verify(root)

    def test_copy_excludes_environment_logs_and_git(self):
        with tempfile.TemporaryDirectory(dir=manage.V0/'runtime') as name:
            root=Path(name);src=root/'source';src.mkdir();dst=root/'copy'
            for name in ('.env','.env.example','demo.json','output.log'):(src/name).write_text('test',encoding='utf-8')
            (src/'.git').mkdir();(src/'.git/config').write_text('test',encoding='utf-8')
            copy_tree(src,dst)
            self.assertEqual({p.name for p in dst.iterdir()},{'.env.example','demo.json'})


if __name__=='__main__':unittest.main()
