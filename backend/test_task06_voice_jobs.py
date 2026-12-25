"""Full-voice checkpoint, pause/resume/cancel, recovery, and low-memory batches."""

import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
import project_manager
import resource_manager


class VoiceJobControlTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.workspace = folder.name
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.manager = resource_manager.get_resource_manager()
        self.manager.set_low_memory_mode(False)
        self.addCleanup(self.manager.set_low_memory_mode, False)
        self.snapshot = SimpleNamespace(
            ram_available_gb=8.0, vram_free_gb=3.0, disk_free_gb=10.0
        )
        snapshot_patch = patch.object(
            self.manager, "snapshot", return_value=self.snapshot
        )
        snapshot_patch.start()
        self.addCleanup(snapshot_patch.stop)

    def _blocks(self, count):
        return [
            {
                "id": index,
                "page_number": index,
                "original_text": f"Line {index}.",
                "tamil_text": f"வரி {index}.",
                "speaker": "Female",
            }
            for index in range(1, count + 1)
        ]

    def _save_project(self, project_id, blocks, voice_job=None):
        data = {
            "id": project_id,
            "title": "Checkpoint test",
            "mode": "book",
            "blocks": blocks,
        }
        if voice_job is not None:
            data["voice_job"] = voice_job
        project_manager.save_project(data, self.workspace)
        return data

    def _fake_generate(self, synth_ids, batch_calls, seen_audio, gate=None):
        def fake_generate(blocks, audio_dir, emotion_override=None, **kwargs):
            self.assertFalse(kwargs.get("acquire_resources"))
            if gate is not None and any(int(block["id"]) > 1 for block in blocks):
                gate.wait(10)
            batch_calls.append([int(block["id"]) for block in blocks])
            results = []
            for block in blocks:
                block_id = int(block["id"])
                out_path = os.path.join(str(audio_dir), f"line_{block_id:04d}.mp3")
                existing = str(block.get("audio_path") or "")
                if (
                    existing
                    and os.path.abspath(existing) == os.path.abspath(out_path)
                    and os.path.isfile(existing)
                ) or os.path.isfile(out_path):
                    seen_audio.append(block_id)
                else:
                    Path(out_path).write_bytes(b"ID3fake-audio")
                    synth_ids.append(block_id)
                results.append(
                    {
                        "id": block_id,
                        "speaker": block.get("speaker") or "Female",
                        "emotion": block.get("emotion") or "Neutral",
                        "text": block.get("tamil_text"),
                        "audio_path": out_path,
                        "engine": "edge-tts",
                        "duration": 1.0,
                    }
                )
            return results

        return fake_generate

    def _patches(self, fake_generate):
        def fake_concat(paths, out_path, *_args, **_kwargs):
            Path(out_path).write_bytes(b"ID3fake-track")
            return out_path

        return (
            patch.object(main.tts_engine, "generate_audio", side_effect=fake_generate),
            patch.object(main, "_concat_audio", side_effect=fake_concat),
        )

    def _start_in_thread(self, payload):
        holder = {}

        def run():
            try:
                with TestClient(main.app) as client:
                    holder["response"] = client.post(
                        "/api/generate-full-voice", json=payload
                    )
            except Exception as exc:  # pragma: no cover - reported in assertion
                holder["error"] = exc

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        self.addCleanup(lambda: thread.join(2))
        return thread, holder

    def _wait_for(self, predicate, label, timeout=15.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            value = predicate()
            if value:
                return value
            time.sleep(0.03)
        self.fail(f"Timed out waiting for {label}")

    def _disk_job(self, project_id):
        project = project_manager.load_project(project_id, self.workspace)
        return project, (project or {}).get("voice_job") or {}

    def test_pause_resume_and_duplicate_active_rejection(self):
        project_id = "pause-resume"
        self._save_project(project_id, self._blocks(3))
        synth_ids, batch_calls, seen_audio = [], [], []
        gate = threading.Event()
        fake_generate = self._fake_generate(synth_ids, batch_calls, seen_audio, gate)
        voice_patch, concat_patch = self._patches(fake_generate)
        with voice_patch, concat_patch:
            thread, holder = self._start_in_thread(
                {
                    "workspace_dir": self.workspace,
                    "project_id": project_id,
                    "batch_size": 1,
                }
            )
            self._wait_for(
                lambda: self._disk_job(project_id)[1].get("completed_ids") == ["1"],
                "first checkpoint",
            )
            paused = self.client.post(
                "/api/generate-full-voice/pause",
                json={"workspace_dir": self.workspace, "project_id": project_id},
            )
            self.assertEqual(paused.status_code, 200)
            self.assertTrue(paused.json()["job"]["paused"])
            self._wait_for(
                lambda: self._disk_job(project_id)[1].get("status") == "paused",
                "paused checkpoint",
            )
            status = self.client.get(
                "/api/generate-full-voice/status",
                params={"workspace_dir": self.workspace, "project_id": project_id},
            )
            self.assertEqual(status.status_code, 200)
            self.assertTrue(status.json()["active"])
            self.assertTrue(status.json()["job"]["paused"])
            self.assertEqual(status.json()["job"]["completed"], 1)

            duplicate = self.client.post(
                "/api/generate-full-voice",
                json={"workspace_dir": self.workspace, "project_id": project_id},
            )
            self.assertEqual(duplicate.status_code, 409)
            time.sleep(0.25)
            self.assertEqual(synth_ids, [1])

            resumed = self.client.post(
                "/api/generate-full-voice/resume",
                json={"workspace_dir": self.workspace, "project_id": project_id},
            )
            self.assertEqual(resumed.status_code, 200)
            self.assertTrue(resumed.json()["resumed"])
            gate.set()
            thread.join(20)
            self.assertNotIn("error", holder)
            response = holder.get("response")
            self.assertIsNotNone(response)
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual(data["count"], 3)
            self.assertEqual([line["id"] for line in data["lines"]], [1, 2, 3])
            self.assertEqual(data["job"]["status"], "completed")
            self.assertEqual(data["job"]["completed"], 3)
            self.assertEqual(synth_ids, [1, 2, 3])

            final_status = self.client.get(
                "/api/generate-full-voice/status",
                params={"workspace_dir": self.workspace, "project_id": project_id},
            ).json()
            self.assertFalse(final_status["active"])
            self.assertFalse(final_status["resumable"])
            self.assertEqual(final_status["job"]["status"], "completed")

    def test_cancel_keeps_valid_checkpoint_and_resume_skips_completed_line(self):
        project_id = "cancel-resume"
        self._save_project(project_id, self._blocks(3))
        synth_ids, batch_calls, seen_audio = [], [], []
        gate = threading.Event()
        fake_generate = self._fake_generate(synth_ids, batch_calls, seen_audio, gate)
        voice_patch, concat_patch = self._patches(fake_generate)
        with voice_patch, concat_patch:
            thread, holder = self._start_in_thread(
                {
                    "workspace_dir": self.workspace,
                    "project_id": project_id,
                    "batch_size": 1,
                }
            )
            self._wait_for(
                lambda: self._disk_job(project_id)[1].get("completed_ids") == ["1"],
                "first checkpoint",
            )
            self.client.post(
                "/api/generate-full-voice/pause",
                json={"workspace_dir": self.workspace, "project_id": project_id},
            )
            self._wait_for(
                lambda: self._disk_job(project_id)[1].get("status") == "paused",
                "paused checkpoint",
            )
            cancelled = self.client.post(
                "/api/generate-full-voice/cancel",
                json={"workspace_dir": self.workspace, "project_id": project_id},
            )
            self.assertEqual(cancelled.status_code, 200)
            self.assertTrue(cancelled.json()["cancel_requested"])
            gate.set()
            thread.join(20)
            self.assertNotIn("error", holder)
            self.assertIsNotNone(holder.get("response"))
            self.assertEqual(holder["response"].status_code, 409)

            project, job = self._disk_job(project_id)
            self.assertEqual(job["status"], "cancelled")
            self.assertEqual(job["completed_ids"], ["1"])
            first_audio = project["blocks"][0].get("audio_path")
            self.assertTrue(first_audio and os.path.isfile(first_audio))
            self.assertEqual(synth_ids[:1], [1])
            self.assertNotIn(3, synth_ids)

            resumed = self.client.post(
                "/api/generate-full-voice/resume",
                json={"workspace_dir": self.workspace, "project_id": project_id},
            )
            self.assertEqual(resumed.status_code, 200, resumed.text)
            data = resumed.json()
            self.assertEqual(data["count"], 3)
            self.assertEqual(data["job"]["id"], job["id"])
            self.assertEqual(data["job"]["status"], "completed")
            self.assertEqual(synth_ids, [1, 2, 3])
            self.assertIn(1, seen_audio)
            self.assertEqual(len(synth_ids), len(set(synth_ids)))

    def test_crash_interrupted_checkpoint_is_reported_and_resumed(self):
        project_id = "crash-recovery"
        blocks = self._blocks(2)
        audio_dir = Path(project_manager.project_audio_dir(project_id, self.workspace))
        audio_dir.mkdir(parents=True, exist_ok=True)
        block_one_audio = audio_dir / "line_0001.mp3"
        block_one_audio.write_bytes(b"ID3cached-audio")
        blocks[0]["audio_path"] = str(block_one_audio)
        self._save_project(
            project_id,
            blocks,
            voice_job={
                "id": "voice-crash-job",
                "project_id": project_id,
                "workspace": self.workspace,
                "total": 2,
                "completed": 1,
                "status": "running",
                "completed_ids": ["1"],
                "options": {
                    "emotion": None,
                    "batch_size": 1,
                    "default_voice_engine": "edge-tts",
                    "low_memory": False,
                },
            },
        )
        status = self.client.get(
            "/api/generate-full-voice/status",
            params={"workspace_dir": self.workspace, "project_id": project_id},
        ).json()
        self.assertFalse(status["active"])
        self.assertTrue(status["resumable"])
        self.assertEqual(status["job"]["status"], "interrupted")
        self.assertEqual(status["job"]["completed"], 1)

        synth_ids, batch_calls, seen_audio = [], [], []
        fake_generate = self._fake_generate(synth_ids, batch_calls, seen_audio)
        voice_patch, concat_patch = self._patches(fake_generate)
        with voice_patch, concat_patch:
            resumed = self.client.post(
                "/api/generate-full-voice/resume",
                json={"workspace_dir": self.workspace, "project_id": project_id},
            )
        self.assertEqual(resumed.status_code, 200, resumed.text)
        data = resumed.json()
        self.assertEqual(data["job"]["id"], "voice-crash-job")
        self.assertEqual(data["job"]["status"], "completed")
        self.assertEqual(data["job"]["completed"], 2)
        self.assertEqual(synth_ids, [2])
        self.assertEqual(seen_audio, [1])

    def test_low_memory_uses_small_batches(self):
        project_id = "low-memory-batches"
        self._save_project(project_id, self._blocks(5))
        synth_ids, batch_calls, seen_audio = [], [], []
        fake_generate = self._fake_generate(synth_ids, batch_calls, seen_audio)
        voice_patch, concat_patch = self._patches(fake_generate)
        with voice_patch, concat_patch:
            response = self.client.post(
                "/api/generate-full-voice",
                json={
                    "workspace_dir": self.workspace,
                    "project_id": project_id,
                    "low_memory": True,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["job"]["options"]["low_memory"])
        self.assertEqual(data["job"]["options"]["batch_size"], 4)
        self.assertEqual(batch_calls, [[1, 2, 3, 4], [5]])
        self.assertEqual(synth_ids, [1, 2, 3, 4, 5])
        self.assertTrue(self.manager.low_memory_enabled())


if __name__ == "__main__":
    unittest.main()
