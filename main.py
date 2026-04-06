"""
Hand-gesture volume controller (cross-platform)

- Captures video from the default webcam (OpenCV)
- Detects a hand and tracks distance between thumb tip (landmark 4)
  and index tip (landmark 8) using MediaPipe
- Maps that distance (approx 30-200 px) to a system-volume range (0-100%)

Backends
--------
- Windows: pycaw/comtypes (COM)
- Linux: wpctl or pactl or amixer

Install
-------
pip install opencv-python mediapipe numpy

# Windows-only extras:
pip install pycaw comtypes

Run
---
python tesing.py

Self-test (no webcam):
python tesing.py --self-test
"""

from __future__ import annotations

import argparse
import platform
import re
import shutil
import subprocess
import urllib.request
from ctypes import POINTER, cast
from pathlib import Path


def _run(cmd: list[str]) -> str:
    completed = subprocess.run(cmd, check=True, capture_output=True, text=True)
    return completed.stdout.strip()


class VolumeController:
    """Cross-platform master volume controller (0-100%)."""

    def __init__(self) -> None:
        self.backend = "none"
        self._init_backend()

    def _init_backend(self) -> None:
        system = platform.system().lower()

        if system == "windows":
            try:
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

                devices = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                self._volume = cast(interface, POINTER(IAudioEndpointVolume))
                self._min_vol = self._volume.GetVolumeRange()[0]
                self._max_vol = self._volume.GetVolumeRange()[1]
                self.backend = "pycaw"
                return
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(f"Windows volume backend unavailable: {exc}") from exc

        if system == "linux":
            if shutil.which("wpctl"):
                self.backend = "wpctl"
                return
            if shutil.which("pactl"):
                self.backend = "pactl"
                return
            if shutil.which("amixer"):
                self.backend = "amixer"
                return
            raise RuntimeError("No Linux volume backend found. Install one of: wpctl, pactl, amixer")

        raise RuntimeError(f"Unsupported platform: {platform.system()}")

    def set_volume_percent(self, percent: float) -> None:
        percent = float(max(0.0, min(100.0, percent)))

        if self.backend == "pycaw":
            vol_db = self._min_vol + (percent / 100.0) * (self._max_vol - self._min_vol)
            self._volume.SetMasterVolumeLevel(vol_db, None)
            return

        if self.backend == "wpctl":
            _run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{percent / 100.0:.3f}"])
            return

        if self.backend == "pactl":
            _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{int(round(percent))}%"])
            return

        if self.backend == "amixer":
            _run(["amixer", "sset", "Master", f"{int(round(percent))}%"])
            return

        raise RuntimeError("No usable volume backend")

    def get_volume_percent(self) -> float:
        if self.backend == "pycaw":
            vol_db = self._volume.GetMasterVolumeLevel()
            return 100.0 * (vol_db - self._min_vol) / (self._max_vol - self._min_vol)

        if self.backend == "wpctl":
            output = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
            match = re.search(r"([0-9]*\.?[0-9]+)", output)
            if not match:
                raise RuntimeError(f"Could not parse wpctl output: {output}")
            return float(match.group(1)) * 100.0

        if self.backend == "pactl":
            output = _run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])  # usually contains xx%
            match = re.search(r"(\d+)%", output)
            if not match:
                raise RuntimeError(f"Could not parse pactl output: {output}")
            return float(match.group(1))

        if self.backend == "amixer":
            output = _run(["amixer", "sget", "Master"])
            match = re.search(r"\[(\d+)%\]", output)
            if not match:
                raise RuntimeError(f"Could not parse amixer output: {output}")
            return float(match.group(1))

        raise RuntimeError("No usable volume backend")


def run_self_test() -> int:
    try:
        vc = VolumeController()
    except Exception as exc:  # noqa: BLE001
        print(f"[self-test] failed to initialize volume backend: {exc}")
        return 1

    print(f"[self-test] backend={vc.backend}")
    try:
        current = vc.get_volume_percent()
        print(f"[self-test] current={current:.1f}%")
        probe = 35.0 if current > 45.0 else 65.0
        vc.set_volume_percent(probe)
        after = vc.get_volume_percent()
        print(f"[self-test] set->{probe:.1f}% readback={after:.1f}%")
        vc.set_volume_percent(current)
        print(f"[self-test] restored={current:.1f}%")
    except Exception as exc:  # noqa: BLE001
        print(f"[self-test] backend error: {exc}")
        return 1
    return 0


def _ensure_hand_landmarker_model(model_path: str | None = None) -> str:
    if model_path:
        path = Path(model_path).expanduser()
        if not path.exists():
            raise RuntimeError(f"Hand landmarker model not found: {path}")
        return str(path)

    cache_path = Path.home() / ".cache" / "bed_rock" / "hand_landmarker.task"
    if cache_path.exists():
        return str(cache_path)

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    model_url = (
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/1/hand_landmarker.task"
    )
    print(f"[info] downloading hand landmarker model to {cache_path}")
    urllib.request.urlretrieve(model_url, cache_path)
    return str(cache_path)



def run_hand_volume_control(camera_index: int = 0, hand_model_path: str | None = None) -> int:
    import cv2
    import mediapipe as mp
    import numpy as np

    use_solutions = hasattr(mp, "solutions")
    hand_landmarker = None
    mp_hands = None
    mp_draw = None

    if use_solutions:
        mp_hands = mp.solutions.hands
        mp_draw = mp.solutions.drawing_utils
        print(f"[info] mediapipe backend=solutions version={getattr(mp, '__version__', 'unknown')}")
    else:
        from mediapipe.tasks import python as mp_tasks
        from mediapipe.tasks.python import vision

        model_path = _ensure_hand_landmarker_model(hand_model_path)
        options = vision.HandLandmarkerOptions(
            base_options=mp_tasks.BaseOptions(model_asset_path=model_path),
            running_mode=vision.RunningMode.IMAGE,
            num_hands=1,
            min_hand_detection_confidence=0.7,
            min_hand_presence_confidence=0.7,
            min_tracking_confidence=0.7,
        )
        hand_landmarker = vision.HandLandmarker.create_from_options(options)
        print(f"[info] mediapipe backend=tasks version={getattr(mp, '__version__', 'unknown')}")

    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open webcam at index {camera_index}")

    vol_ctrl = VolumeController()
    print(f"[info] volume backend={vol_ctrl.backend}")

    try:
        if use_solutions:
            with mp_hands.Hands(
                static_image_mode=False,
                max_num_hands=1,
                min_detection_confidence=0.7,
                min_tracking_confidence=0.7,
            ) as hands:
                while True:
                    ret, frame = cap.read()
                    if not ret:
                        break

                    frame = cv2.flip(frame, 1)
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    result = hands.process(rgb)

                    if result.multi_hand_landmarks:
                        hand_lms = result.multi_hand_landmarks[0]
                        h, w, _ = frame.shape

                        thumb_tip = hand_lms.landmark[4]
                        index_tip = hand_lms.landmark[8]

                        cx_thumb, cy_thumb = int(thumb_tip.x * w), int(thumb_tip.y * h)
                        cx_index, cy_index = int(index_tip.x * w), int(index_tip.y * h)

                        mp_draw.draw_landmarks(frame, hand_lms, mp_hands.HAND_CONNECTIONS)
                        cv2.circle(frame, (cx_thumb, cy_thumb), 10, (255, 0, 0), -1)
                        cv2.circle(frame, (cx_index, cy_index), 10, (255, 0, 0), -1)
                        cv2.line(frame, (cx_thumb, cy_thumb), (cx_index, cy_index), (0, 255, 0), 2)

                        distance = np.hypot(cx_index - cx_thumb, cy_index - cy_thumb)
                        min_dist, max_dist = 30, 200
                        vol_percent = float(np.interp(distance, [min_dist, max_dist], [0, 100]))
                        vol_ctrl.set_volume_percent(vol_percent)

                        cv2.putText(
                            frame,
                            f"Vol: {int(vol_percent)}%",
                            (10, 50),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            1.2,
                            (0, 255, 0),
                            2,
                        )

                    cv2.imshow("Hand Volume Control (press 'q' to quit)", frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
        else:
            while True:
                ret, frame = cap.read()
                if not ret:
                    break

                frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                result = hand_landmarker.detect(mp_image)

                if result.hand_landmarks:
                    landmarks = result.hand_landmarks[0]
                    h, w, _ = frame.shape

                    thumb_tip = landmarks[4]
                    index_tip = landmarks[8]

                    cx_thumb, cy_thumb = int(thumb_tip.x * w), int(thumb_tip.y * h)
                    cx_index, cy_index = int(index_tip.x * w), int(index_tip.y * h)

                    cv2.circle(frame, (cx_thumb, cy_thumb), 10, (255, 0, 0), -1)
                    cv2.circle(frame, (cx_index, cy_index), 10, (255, 0, 0), -1)
                    cv2.line(frame, (cx_thumb, cy_thumb), (cx_index, cy_index), (0, 255, 0), 2)

                    distance = np.hypot(cx_index - cx_thumb, cy_index - cy_thumb)
                    min_dist, max_dist = 30, 200
                    vol_percent = float(np.interp(distance, [min_dist, max_dist], [0, 100]))
                    vol_ctrl.set_volume_percent(vol_percent)

                    cv2.putText(
                        frame,
                        f"Vol: {int(vol_percent)}%",
                        (10, 50),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        1.2,
                        (0, 255, 0),
                        2,
                    )

                cv2.imshow("Hand Volume Control (press 'q' to quit)", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        if hand_landmarker is not None:
            hand_landmarker.close()

    cap.release()
    cv2.destroyAllWindows()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Hand gesture volume controller")
    parser.add_argument("--self-test", action="store_true", help="Test volume backend without webcam")
    parser.add_argument("--camera-index", type=int, default=0, help="Webcam index for OpenCV VideoCapture")
    parser.add_argument("--hand-model-path", default=None, help="Optional path to hand_landmarker.task for MediaPipe Tasks backend")
    args = parser.parse_args()

    if args.self_test:
        return run_self_test()
    return run_hand_volume_control(camera_index=args.camera_index, hand_model_path=args.hand_model_path)


if __name__ == "__main__":
    raise SystemExit(main())
