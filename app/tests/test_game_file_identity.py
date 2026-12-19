"""Windows pathname and descriptor APIs can disagree about ctime for the same PE."""
from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import game_sequence
import msbuild_game
import test_msbuild_game


_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")


def metadata(info, **changes):
    return SimpleNamespace(**({name:getattr(info,name) for name in (*_FIELDS,"st_mode")} | changes))


class GameFileIdentity(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name).resolve()
        self.pe=self.root/"FixtureGame.exe"
        test_msbuild_game.MSBuildGameTests.image(self.pe)
        self.stat=self.pe.lstat()
        self.path_id=msbuild_game._stat_tuple(self.stat)

    def fstat(self, *, during_read=False, replace_inode=False):
        count=[]
        def actual(fd):
            count.append(fd)
            stat=os.fstat(fd)
            return metadata(stat,st_ctime_ns=self.path_id[-1]+300+(100 if during_read and len(count)>1 else 0),
                            st_ino=stat.st_ino+int(replace_inode))
        return count, actual

    def test_cross_api_ctime_can_differ_but_digest_and_inode_are_verified(self):
        count,actual=self.fstat()
        verified=msbuild_game._snapshot(self.pe,"x64")
        with patch.object(msbuild_game,"os",SimpleNamespace(fstat=actual)):
            result=msbuild_game._snapshot(self.pe,"x64")
        self.assertEqual(result,verified)
        self.assertEqual(result.ctime,self.path_id[-1])
        self.assertEqual(len(count),2)
        _,changed=self.fstat(replace_inode=True)
        with patch.object(msbuild_game,"os",SimpleNamespace(fstat=changed)),self.assertRaises(ValueError):
            msbuild_game._snapshot(self.pe,"x64")

    def test_each_api_must_remain_stable_while_hashing(self):
        _,mutated=self.fstat(during_read=True)
        with patch.object(msbuild_game,"os",SimpleNamespace(fstat=mutated)),self.assertRaises(ValueError):
            msbuild_game._snapshot(self.pe,"x64")
        count,alternate=self.fstat()
        lstat=Path.lstat
        def changed_path(path,*args,**kwargs):
            info=lstat(path,*args,**kwargs)
            if path==self.pe and len(count)>1:
                return metadata(info,st_ctime_ns=info.st_ctime_ns+50)
            return info
        with patch.object(msbuild_game,"os",SimpleNamespace(fstat=alternate)), \
                patch.object(Path,"lstat",changed_path),self.assertRaises(ValueError):
            msbuild_game._snapshot(self.pe,"x64")

    def test_pinned_launch_allows_cross_api_ctime_but_rejects_handle_or_path_drift(self):
        artifact=msbuild_game._snapshot(self.pe,"x64")
        game=msbuild_game.VerifiedGame(self.pe,artifact,True)
        sequence=game_sequence.GameSequence.__new__(game_sequence.GameSequence)
        sequence.cancel=Event()
        sequence.plan=SimpleNamespace(workspace=self.root)
        now=metadata(self.stat,st_ctime_ns=self.path_id[-1]+300)
        with self.pe.open("rb") as pinned:
            pinned_identity=game_sequence._identity(now)
            with patch.object(game_sequence,"os",SimpleNamespace(fstat=lambda _:now)):
                sequence._check_image(None,game,pinned,pinned_identity)
                changed=replace(artifact,ctime=artifact.ctime+1)
                with self.assertRaises(ValueError):
                    sequence._check_image(None,msbuild_game.VerifiedGame(self.pe,changed,True),pinned,pinned_identity)
                now.st_ctime_ns+=5
                with self.assertRaises(ValueError):
                    sequence._check_image(None,game,pinned,pinned_identity)
