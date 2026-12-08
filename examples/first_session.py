"""Append two test clips and find the color bars by a human annotation."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx


def main() -> None:
    base_url = "http://127.0.0.1:8765"
    with TemporaryDirectory() as temp, httpx.Client(base_url=base_url, timeout=30) as api:
        clips = [
            ("test-pattern.mp4", "testsrc2=size=640x360:rate=25:duration=2"),
            ("bars.mp4", "smptebars=size=640x360:rate=25:duration=3"),
        ]
        for name, source in clips:
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", source,
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(Path(temp) / name),
            ], check=True)

        session = api.post("/v1/sessions", json={"title": "Color bars / signal check"})
        sid = session.raise_for_status().json()["id"]
        print(f"Session: {base_url}/#session={sid}")
        route = f"/v1/sessions/{sid}"
        end_ms = 0
        for name, _ in clips:
            with (Path(temp) / name).open("rb") as video:
                response = api.post(
                    f"{route}/chunks", params={"expected_start_ms": end_ms},
                    headers={"Idempotency-Key": name}, files={"file": (name, video, "video/mp4")},
                )
            chunk = response.raise_for_status().json()
            end_ms = chunk["end_ms"]
            print(f"{name}: [{chunk['start_ms']}, {end_ms}) ms")

        note = api.post(f"{route}/annotations", json={
            "chunk_id": chunk["id"], "start_ms": chunk["start_ms"], "end_ms": end_ms,
            "text": "Signal check: SMPTE color bars appear.",
        }).raise_for_status().json()
        hits = api.get("/v1/search", params={
            "query": "SMPTE", "session_id": sid,
        }).raise_for_status().json()["hits"]
        match = next(hit for hit in hits if hit["id"] == note["id"])
        print(f"Found: {match['text']} [{match['start_ms']}, {match['end_ms']}) ms")
        print(f"Play source: {base_url}{match['media_url']}")


if __name__ == "__main__":
    main()
