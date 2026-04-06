# Hand Gesture Volume Control

Control your system master volume using a webcam and hand gestures.
The app tracks the distance between your thumb tip and index tip, then maps that distance to a 0-100% volume range.

## What It Does

- Captures webcam frames with OpenCV.
- Detects one hand with MediaPipe.
- Uses thumb/index fingertip distance to set system volume.
- Supports:
  - **Linux** via `wpctl`, `pactl`, or `amixer`
  - **Windows** via `pycaw` + `comtypes`

## Requirements

- Python 3.10+
- A working webcam
- OS audio backend support:
  - Linux: at least one of `wpctl`, `pactl`, `amixer`
  - Windows: `pycaw`/`comtypes` (already in `requirements.txt`)

## Setup

```bash
cd /home/enigmatix/control_volume
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install mediapipe
```

> `main.py` imports `mediapipe`, so install it even though it is not pinned in `requirements.txt` yet.

## Run

Start gesture volume control:

```bash
python main.py
```

Run backend-only self-test (no webcam):

```bash
python main.py --self-test
```

Use a different camera index:

```bash
python main.py --camera-index 1
```

Optionally provide a local MediaPipe hand model path (for Tasks backend):

```bash
python main.py --hand-model-path /path/to/hand_landmarker.task
```

## Controls

- Bring thumb and index finger closer to lower volume.
- Move them farther apart to raise volume.
- Press `q` in the preview window to quit.

## Troubleshooting

- `Cannot open webcam at index ...`
  - Check camera permissions and try `--camera-index 1` (or another index).
- `No Linux volume backend found...`
  - Install one of: `wpctl`, `pactl`, or `amixer`.
- Model download issues (MediaPipe Tasks backend)
  - Ensure internet access or pass `--hand-model-path` to a local `.task` file.
- Volume does not change on Linux
  - Verify your active sink and that your selected backend command works from shell.

## Notes

- macOS is currently not supported by the volume backend implementation in `main.py`.
- On first run with the MediaPipe Tasks backend, the hand model may be downloaded to:
  - `~/.cache/bed_rock/hand_landmarker.task`

