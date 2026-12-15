from fedit.doctor import doctor


def test_doctor_reports_missing_ffmpeg(monkeypatch):
    monkeypatch.setenv("PATH", "")

    report = doctor()

    assert report["ffmpeg"] is False
    assert report["ffmpeg_has_libass"] is False


def test_doctor_reports_assets_and_gpu():
    report = doctor()

    assert report["gpu"] in ("cuda", "mps", "cpu")
    assert report["fonts_dir"].endswith("fonts")
    assert report["luts_dir"].endswith("luts")
    assert report["whisper_backend"] in ("faster-whisper", "mlx-whisper")
