"""Read-only Cyfit 0x7B queries; preserve each BLE notification boundary."""
from __future__ import annotations

import queue
import struct
import threading
import time
from dataclasses import dataclass

from ..btotatool import transport as tp

INFO_TYPES = {
    0: "全部",
    1: "设备名称",
    2: "固件版本",
    3: "构建时间",
    4: "Git ID",
    5: "模组版本",
}
MAX_INFO_BYTES = 4096


class DeviceInfoError(tp.TransportError):
    pass


@dataclass(frozen=True)
class InfoValue:
    type: int
    raw: bytes

    @property
    def label(self):
        return INFO_TYPES.get(self.type, "未知类型")

    @property
    def text(self):
        return self.raw.decode("utf-8") if self.raw else "（当前不可用）"


@dataclass(frozen=True)
class DeviceInfoResult:
    query_type: int
    payload: bytes
    values: tuple


def decode_info(payload, query_type):
    values, seen, offset = [], set(), 0
    while offset < len(payload):
        if len(payload) - offset < 2:
            raise DeviceInfoError("0x7B TLV 头不完整")
        kind, length = payload[offset:offset + 2]
        offset += 2
        if kind == 0 or kind in seen or (query_type and kind != query_type):
            raise DeviceInfoError("0x7B 返回类型重复或与请求不符")
        if length > 63 or length > len(payload) - offset:
            raise DeviceInfoError("0x7B TLV 长度无效或内容不完整")
        raw = payload[offset:offset + length]
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise DeviceInfoError("0x7B 返回值不是有效 UTF-8") from error
        if b"\0" in raw:
            raise DeviceInfoError("0x7B 返回值含有协议外的 NUL 字节")
        values.append(InfoValue(kind, raw))
        seen.add(kind)
        offset += length
    return DeviceInfoResult(query_type, bytes(payload), tuple(values))


class InfoBleTransport(tp.BleTransport):
    """Route info/Shell pushes separately from fixed 20-byte control replies."""

    def __init__(self, *args, **kwargs):
        self._info_active = threading.Event()
        self._info_overflow = threading.Event()
        self._info_packets = queue.Queue(maxsize=256)
        self._info_broken = False
        self._shell_session = 0
        self._shell_packets = queue.Queue(maxsize=128)
        self._shell_overflow = threading.Event()
        super().__init__(*args, **kwargs)

    def _on_notify(self, sender, data):
        data = bytes(data)
        if data[:1] == b'\x7a' and len(data) >= 2 and data[1] in (0x80, 0x81):
            if self._shell_session and (len(data) < 4 or
                    struct.unpack_from('<H', data, 2)[0] == self._shell_session):
                try:
                    self._shell_packets.put_nowait(data)
                except queue.Full:
                    self._shell_overflow.set()
            return
        if data[:1] != b"\x7b":
            return super()._on_notify(sender, data)
        if self._info_active.is_set():
            self._logln("0x7B RX: " + data.hex(" "))
            try:
                self._info_packets.put_nowait(data)
            except queue.Full:
                self._info_overflow.set()

    def start_shell_push(self, session):
        while not self._shell_packets.empty():
            self._shell_packets.get_nowait()
        self._shell_overflow.clear()
        self._shell_session = session

    def end_shell_push(self, session):
        if self._shell_session == session:
            self._shell_session = 0

    def read_shell_push(self, timeout):
        if self._shell_overflow.is_set():
            raise tp.TransportError('Shell 推送接收队列溢出，请继续查询缓存结果')
        try:
            return self._shell_packets.get(timeout=timeout)
        except queue.Empty:
            return None

    def query_info(self, query_type=0, timeout=8, cancel=None):
        if not isinstance(query_type, int) or not 0 <= query_type <= 255:
            raise ValueError("设备信息类型必须为 0～255")
        if timeout <= 0:
            raise ValueError("查询超时必须大于 0")
        if self._info_broken:
            raise DeviceInfoError("上次 0x7B 查询未完整结束，请断开重连后再查询")
        if self._info_active.is_set():
            raise DeviceInfoError("已有设备信息查询正在进行")
        cancel = cancel or threading.Event()
        if cancel.is_set():
            raise DeviceInfoError("已停止设备信息查询")
        while not self._info_packets.empty():
            self._info_packets.get_nowait()
        self._info_overflow.clear()
        self._info_active.set()
        payload, total = bytearray(), None
        deadline = time.monotonic() + timeout
        try:
            # Exactly two bytes; no Shell framing, padding or checksum.
            self.write(bytes((0x7B, query_type)))
            while True:
                if cancel.is_set():
                    raise DeviceInfoError("已停止设备信息查询")
                if self._info_overflow.is_set():
                    raise DeviceInfoError("0x7B 接收队列溢出")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise DeviceInfoError("0x7B 应答超时；请确认手表已更新配套固件")
                try:
                    frame = self._info_packets.get(timeout=min(.1, remaining))
                except queue.Empty:
                    continue
                if len(frame) < 3:
                    raise DeviceInfoError("0x7B 响应头不完整")
                length = struct.unpack_from("<H", frame, 1)[0]
                if length > MAX_INFO_BYTES or (total is not None and length != total):
                    raise DeviceInfoError("0x7B 总长度异常或分包总长度不一致")
                total = length
                if len(frame) == 3 and total:
                    raise DeviceInfoError("0x7B 分包没有有效数据")
                payload.extend(frame[3:])
                if len(payload) > total:
                    raise DeviceInfoError("0x7B 收到的数据超过声明总长度")
                if len(payload) == total:
                    return decode_info(payload, query_type)
        except Exception as error:
            # No request ID/offset exists: late chunks cannot safely join a retry.
            self._info_broken = True
            raise DeviceInfoError("%s；请断开重连后再查询 0x7B" % error) from error
        finally:
            self._info_active.clear()
