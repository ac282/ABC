# 树莓派摄像头接入手册

目标热点：

- SSID：`Xiaomi 14`
- 密码：`12345678`
- 电脑当前已连接此热点；树莓派加入后，电脑才能访问它的视频流。

## 方式 A：SD 卡配置（没有显示器时）

适用于 Raspberry Pi OS Bullseye/MotionEyeOS 等使用 boot 分区 + wpa_supplicant 的系统。

1. 给树莓派断电，取下 microSD 卡，插入电脑读卡器。
2. 电脑会出现一个名为 `boot`（Bookworm 为 `bootfs`）的小分区。
3. 把本目录的 `wpa_supplicant.conf` 复制到该分区根目录。
4. 把本目录的空文件 `ssh` 也复制到根目录（用于开启 SSH）。
5. 安全弹出 SD 卡，插回树莓派，上电。
6. 在手机的“Xiaomi 14 热点 → 已连接设备”里找树莓派 IP；或告诉我们，我们在电脑上扫描。

注意：

- 如果系统是 **Raspberry Pi OS Bookworm**，它使用 NetworkManager，旧的 `wpa_supplicant.conf` 开机导入可能不生效。此时最好接显示器/键盘，执行：
  ```
  nmcli device wifi connect "Xiaomi 14" password "12345678"
  hostname -I
  ```
- 如果树莓派是 MotionEyeOS，配置好 Wi-Fi 后通常直接在浏览器打开 `http://<树莓派IP>` 即可看到摄像头页面。
- 如果系统没有开 SSH，SD 卡上的空 `ssh` 文件就是用来开启 SSH 的；前提是系统镜像支持该机制。

## 方式 B：显示器 + 键盘

1. 给树莓派接 HDMI 显示器和 USB 键盘。
2. 登录系统，打开 Wi-Fi 设置，连接 `Xiaomi 14`，密码 `12345678`。
3. 在终端执行：

   ```bash
   hostname -I
   ```

4. 把输出的 IP 发给我们，或直接在控制台底部“摄像头”页签填入：

   ```text
   http://<树莓派IP>:8080/stream
   ```

## 视频流服务

如果树莓派上没有现成的摄像头 Web 服务，在树莓派终端运行：

```bash
sudo apt update
sudo apt install -y ustreamer
ustreamer --host=0.0.0.0 --port=8080 --format=MJPEG
```

然后在电脑的摄像头面板填：

```text
http://<树莓派IP>:8080/stream
```

如果树莓派用的不是 `ustreamer`，也可以使用 Motion（默认 `:8081`）或 mjpg-streamer
（`http://<IP>:8080/?action=stream`）。

## 需要提供给我们的信息

- 树莓派的 IP
- 系统类型/版本（Raspberry Pi OS？MotionEyeOS？）
- SSH 用户名（如果需要我们配置视频流）
