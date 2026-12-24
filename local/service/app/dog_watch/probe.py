"""调试视频源：连上流，打印分辨率 / 帧率 / 断线情况，可截图、可弹窗预览、可录一段 mp4。

在 backend/ 目录：
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.probe --source "rtsp://admin:密码@192.168.1.64:554/stream2"
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.probe --source sub --show
    ..\\.venv-dogwatch\\Scripts\\python.exe -m app.dog_watch.probe --source main --seconds 60 --record
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import cv2

from app.dog_watch import paths
from app.dog_watch.config import mask_url, resolve_source
from app.dog_watch.stream import LiveStream


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="dog_watch 视频源调试")
    ap.add_argument("--source", required=True, help="rtsp 地址 / 文件 / 摄像头序号 / main / sub")
    ap.add_argument("--seconds", type=float, default=10.0, help="运行时长，0 = 直到 Ctrl+C / q")
    ap.add_argument("--show", action="store_true", help="弹窗预览（按 q 退出）")
    ap.add_argument("--snapshot", action="store_true", help="保存首帧截图到 raw_videos/")
    ap.add_argument("--record", action="store_true", help="把这段时间的画面录成 mp4 到 raw_videos/")
    args = ap.parse_args(argv)

    source = resolve_source(args.source)
    print(f"[probe] 连接 {mask_url(source)} ...")
    stream = LiveStream(source, realtime_file=True)
    stream.start()

    first = stream.wait_next(timeout=15.0)
    if first is None:
        print(f"[probe] 15 秒内没有拿到画面。最后错误：{stream.stats.last_error or '无'}")
        print("[probe] 排查：IP/端口 554 是否通、用户名密码、App 里是否开启 RTSP/ONVIF、stream1/stream2 路径。")
        stream.stop()
        return 1

    st = stream.stats
    print(f"[probe] 已连接：{st.width}x{st.height}，标称 {st.fps_nominal:.1f} fps")
    stamp = time.strftime("%Y%m%d_%H%M%S")
    if args.snapshot:
        p = os.path.join(paths.raw_videos_dir(), f"snapshot_{stamp}.jpg")
        cv2.imwrite(p, first.image)
        print(f"[probe] 截图：{p}")

    writer = None
    if args.record:
        p = os.path.join(paths.raw_videos_dir(), f"probe_{stamp}.mp4")
        fps = st.fps_nominal if 1 <= st.fps_nominal <= 60 else 15.0
        h, w = first.image.shape[:2]
        writer = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        print(f"[probe] 录制到：{p}")

    t_end = time.time() + args.seconds if args.seconds > 0 else float("inf")
    last_seq = first.seq
    last_report = time.time()
    try:
        while time.time() < t_end:
            f = stream.wait_next(last_seq, timeout=6.0)
            if f is None:
                if st.eof:
                    print("[probe] 文件读完")
                    break
                print(f"[probe] 6 秒无新帧（重连 {st.reconnects} 次，错误：{st.last_error}）")
                continue
            last_seq = f.seq
            if writer is not None:
                writer.write(f.image)
            if args.show:
                cv2.imshow("dog_watch probe", f.image)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            if time.time() - last_report >= 2.0:
                last_report = time.time()
                print(
                    f"[probe] 帧 {st.frames}  实测 {st.fps_measured:.1f} fps  "
                    f"重连 {st.reconnects}  {'在线' if st.connected else '离线'}"
                )
    except KeyboardInterrupt:
        pass
    finally:
        stream.stop()
        if writer is not None:
            writer.release()
        if args.show:
            cv2.destroyAllWindows()
    print(f"[probe] 结束：共 {st.frames} 帧，重连 {st.reconnects} 次")
    return 0


if __name__ == "__main__":
    sys.exit(main())
