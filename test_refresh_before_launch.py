import unittest, tempfile, json
from pathlib import Path
from unittest.mock import patch
import refresh_before_launch as r

def package(folder,cat="TFR",value=b"x"):
    folder.mkdir(parents=True)
    (folder/"manifest.json").write_text(json.dumps({"manufacturer":"OpenAirspace","title":"OpenAirspace USA Class "+cat,"content_type":"SCENERY"}))
    for n in ("airspace.bgl","modellib.bgl"):(folder/n).write_bytes(value)
    (folder/"layout.json").write_text(json.dumps({"content":[{"path":n,"size":len(value)} for n in ("airspace.bgl","modellib.bgl")]}))
    return folder

class RefreshTests(unittest.TestCase):
    @patch("refresh_before_launch.game_running",return_value=False)
    def test_verified_deploy_and_remove(self,_):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);c=root/"Community";c.mkdir();b=root/"backups"
            old=package(c/r.name("TFR"),value=b"old")
            untouched=package(c/r.name("B"),"B")
            before=r.validate(untouched,"B")
            candidate=package(root/"new",value=b"new")
            self.assertEqual(r.deploy(c,"TFR",candidate,b),r.validate(old,"TFR"))
            self.assertEqual((old/"airspace.bgl").read_bytes(),b"new")
            self.assertEqual(len(list(b.iterdir())),1)
            r.deploy(c,"TFR",None,b)
            self.assertFalse(old.exists());self.assertEqual(r.validate(untouched,"B"),before)
    @patch("refresh_before_launch.game_running",return_value=False)
    def test_bad_source_does_not_overwrite(self,_):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);c=root/"Community";c.mkdir();old=package(c/r.name("TFR"))
            before=r.validate(old,"TFR");candidate=package(root/"new")
            (candidate/"airspace.bgl").write_bytes(b"bad")
            with self.assertRaises(ValueError):r.deploy(c,"TFR",candidate,root/"backups")
            self.assertEqual(r.validate(old,"TFR"),before)
    @patch("refresh_before_launch.game_running",return_value=True)
    def test_never_modify_running_sim(self,_):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);c=root/"Community";c.mkdir();old=package(c/r.name("TFR"))
            with self.assertRaises(RuntimeError):r.deploy(c,"TFR",None,root/"backups")
            self.assertTrue(old.exists())
    @patch("refresh_before_launch.game_running",return_value=False)
    def test_network_failure_removes_only_stale_tfr(self,_):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);c=root/"Community";c.mkdir();cache=root/"cache"
            old=package(c/r.name("TFR"));fixed=package(c/r.name("B"),"B")
            snap={"checked_at":"test","layers":{"TFR":{"status":"stale"},"B":{"status":"stale"}}}
            with patch("startup_data.startup",return_value=snap) as fetch:
                result=r.refresh(cache,c,None,classes=("B","TFR"))
                fetch.assert_called_once()
            self.assertFalse(old.exists());self.assertTrue(fixed.exists());self.assertIn("removed",result["layers"]["TFR"]["result"])
    def test_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=package(Path(d)/"new")
            (p/"layout.json").write_text(json.dumps({"content":[{"path":"../other","size":1}]}))
            with self.assertRaises(ValueError):r.validate(p,"TFR")

if __name__=="__main__":unittest.main()
