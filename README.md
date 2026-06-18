# cam_ros2

ROS 2 Humble ベースで、2台の USB カメラ画像を常時 publish し、必要なときだけエピソード単位で保存するためのリポジトリです。

このリポジトリに含まれるもの:

- 2台のUSBカメラを OpenCV `VideoCapture` で取得する ROS2 ノード
- `/camera0/image_raw` と `/camera1/image_raw` の publish
- `/start_episode` と `/stop_episode` サービスによる録画制御
- Docker で動かすための `docker/Dockerfile`
- Docker Compose で起動するための `compose.yaml`

## ディレクトリ構成

```text
cam_ros2/
├─ agent.md
├─ README.md
├─ compose.yaml
├─ docker/
│  ├─ Dockerfile
└─ src/
   └─ dual_camera_dataset/
```

録画データは実行後に `dataset/` 配下へ保存されます。

## 前提環境

ホスト側で必要なもの:

- Docker
- Docker Compose v2
- 2台のUSBカメラ
- Linux 環境で `/dev/video0` と `/dev/video1` が見えること

確認コマンド:

```bash
ls /dev/video*
```

2台のカメラが認識されているか確認します。

必要なら詳細確認:

```bash
v4l2-ctl --list-devices
```

`v4l-utils` が未導入ならホストにインストールしてください。

## 何が起動するか

Compose で起動すると、コンテナ内で以下のノードが動きます。

- `dual_camera_recorder`

このノードは以下を行います。

- カメラ0とカメラ1を別スレッドで常時取り込み
- 最新フレームをメモリに保持
- `/camera0/image_raw` と `/camera1/image_raw` に publish
- 録画 OFF の間は保存しない
- 録画 ON の間だけ PNG と CSV を保存する

## 実行手順

### 1. リポジトリのルートへ移動

```bash
cd /home/wrs/nagai/cam_ros2
```

### 2. GUIを使う場合はX11アクセスを許可

`rqt_image_view` などをホスト側から使う場合に必要です。

```bash
xhost +local:docker
```

GUIを使わないなら、この手順は省略できます。

### 3. イメージをビルド

```bash
docker compose -f build
```

このビルドで実行される内容:

- ROS 2 Humble ベースイメージ取得
- OpenCV / cv_bridge / colcon の導入
- `src/` のコピー
- `colcon build --symlink-install`

### 4. ノードを起動

```bash
docker compose -f up
```

バックグラウンドで起動する場合:

```bash
docker compose -f up -d
```

### 5. 別ターミナルでトピック確認

```bash
docker exec -it dual_camera_recorder bash
```

コンテナ内で:

```bash
source /opt/ros/humble/setup.bash
source /workspace/install/setup.bash
ros2 topic list
```

期待するトピック:

- `/camera0/image_raw`
- `/camera1/image_raw`

### 6. 画像が流れているか確認

コンテナ内で:

```bash
source /opt/ros/humble/setup.bash
source /workspace/install/setup.bash
ros2 topic hz /camera0/image_raw
```

または:

```bash
source /opt/ros/humble/setup.bash
source /workspace/install/setup.bash
rqt_image_view
```

## 録画の開始と停止

### 録画開始

コンテナ内で:

```bash
source /opt/ros/humble/setup.bash
source /workspace/install/setup.bash
ros2 service call /start_episode std_srvs/srv/Trigger
```

成功すると、新しいエピソードディレクトリが作られます。

例:

```text
dataset/
└─ episode_000001/
   ├─ cam0/
   ├─ cam1/
   ├─ frames.csv
   └─ episode_meta.yaml
```

### 録画停止

```bash
source /opt/ros/humble/setup.bash
source /workspace/install/setup.bash
ros2 service call /stop_episode std_srvs/srv/Trigger
```

停止時に `episode_meta.yaml` が確定します。

## 単発撮影（プランナブリッジ連携）

`/start_episode`〜`/stop_episode` のフリーラン録画とは別に、プランナ側が「ロボットが静止した1点」で index 指定の単発撮影を要求する経路があります。常時 publish や録画とは独立して動きます。

- 受信トピック: `/one_planner_bridge/capture_request` (`std_msgs/String`, JSON)
- 送信トピック: `/one_planner_bridge/capture_done` (`std_msgs/String`, JSON)

リクエスト JSON:

```json
{"sample_index": 0, "tag": "grasp", "dir": "/workspace/dataset/policy_captures"}
```

- `sample_index`（`index` でも可, 必須): 保存ファイル名に使う通し番号
- `tag`（任意）: 応答にそのまま載るラベル
- `dir`（任意）: 保存先。省略時は `capture_output_dir`（既定 `<dataset_root>/policy_captures`）

動作: camera0 を `<index:06d>_cam1.<fmt>`、camera1 を `<index:06d>_cam2.<fmt>` として保存し、`capture_done` を返します。撮影は capture スレッドが常時保持する最新フレームを掴むだけなので、`publish_fps` には依存しません。

応答 JSON（成功）:

```json
{"index":0,"tag":"grasp","stamp_ns":...,"ok":true,
 "cam1_path":"...","cam2_path":"...","cam0_timestamp":...,"cam1_timestamp":...}
```

カメラ未取得や書き込み失敗時はノードを落とさず `{"ok": false, "error": "..."}` を返します。

動作確認例（コンテナ内）:

```bash
source /opt/ros/humble/setup.bash && source /workspace/install/setup.bash
ros2 topic echo /one_planner_bridge/capture_done &
ros2 topic pub --once /one_planner_bridge/capture_request std_msgs/msg/String \
  '{data: "{\"sample_index\":0,\"dir\":\"/workspace/dataset/policy_captures\"}"}'
```

## 保存されるデータ

保存先:

- ホスト側: `./dataset`
- コンテナ内: `/workspace/dataset`

保存構造:

```text
dataset/
  episode_000001/
    cam0/
      000000.png
      000001.png
    cam1/
      000000.png
      000001.png
    frames.csv
    episode_meta.yaml
```

### frames.csv

列:

- `frame_index`
- `cam0_image`
- `cam1_image`
- `cam0_timestamp`
- `cam1_timestamp`
- `record_timestamp`

### episode_meta.yaml

主な内容:

- `episode_id`
- `start_time`
- `end_time`
- `duration_sec`
- `camera0`
- `camera1`
- `image_format`
- `dropped_frame_counts`
- `notes`

## パラメータ変更

現在の compose 設定では以下を指定しています。

- `camera0_device:=0`
- `camera1_device:=1`
- `dataset_root:=/workspace/dataset`

別のデバイス番号を使う場合は [compose.yaml](/home/wrs/nagai/cam_ros2/compose.yaml) の `command` を変更します。

例:

```yaml
-p camera0_device:=2
-p camera1_device:=4
```

### カメラの by-path 固定

`/dev/videoN` の番号は再起動や抜き差しで入れ替わります。さらに同一型番のカメラ（例: VGA USB Camera 2台）は `by-id` が同じ文字列になり区別できません。このため [compose.yaml](/home/wrs/nagai/cam_ros2/compose.yaml) では **USBポート位置（by-path）** を `/dev/video0`・`/dev/video1` に固定し、ノードへは番号 `0`/`1` を渡しています。

```yaml
devices:
  - source: /dev/v4l/by-path/pci-0000:80:14.0-usb-0:4.4:1.0-video-index0
    target: /dev/video0
    permissions: rwm
  - source: /dev/v4l/by-path/pci-0000:80:14.0-usb-0:7.1:1.0-video-index0
    target: /dev/video1
    permissions: rwm
```

別のカメラ／ポートを使う場合は `v4l2-ctl --list-devices` と `ls /dev/v4l/by-path/` で対象の by-path を確認し、`source` を差し替えてください。

### カメラ取り込みの実装メモ

[camera.py](/home/wrs/nagai/cam_ros2/src/dual_camera_dataset/dual_camera_dataset/camera.py) では `cv2.VideoCapture(dev, cv2.CAP_V4L2)` と無圧縮 YUYV を明示しています。

- **V4L2 バックエンド明示**: 既定の GStreamer バックエンドだと2台目のストリームが間欠的に失敗し再接続を繰り返すため
- **YUYV（無圧縮）**: MJPG はフレームごとの JPEG デコードが GIL を保持し、publish タイマを枯渇させるため。640x480×2台は USB2 帯域に収まり 30fps 取得できる
- capture ループ末尾の僅かな `sleep` で GIL を解放し、rclpy spin スレッドの publish／撮影要求処理を確実に回している

ノード側で使える主なパラメータ:

- `camera0_device`
- `camera1_device`
- `camera0_frame_id`
- `camera1_frame_id`
- `camera_width`
- `camera_height`
- `camera_fps`
- `publish_fps`
- `dataset_root`
- `writer_queue_size`
- `reconnect_interval_sec`
- `image_format`
- `episode_notes`

## 停止方法

フォアグラウンド実行時:

```bash
Ctrl+C
```

バックグラウンド実行時:

```bash
docker compose -f down
```

## よくある確認ポイント

### カメラが開けない

以下を確認します。

- ホストに `/dev/video0` と `/dev/video1` が存在するか
- 他プロセスがカメラを掴んでいないか
- USB帯域不足がないか

### トピックは出るが保存されない

以下を確認します。

- `/start_episode` を呼んだか
- `dataset/episode_xxxxxx/` が作成されているか
- `/stop_episode` 実行時にエラーが出ていないか

### 画像保存が遅い

現在は PNG 保存です。I/O やCPUが詰まると `dropped_frame_counts.writer_queue` が増える可能性があります。

## 開発メモ

実装本体は [src/dual_camera_dataset](/home/wrs/nagai/cam_ros2/src/dual_camera_dataset) にあります。Dockerなしで直接 ROS2 環境上で動かすこともできますが、このリポジトリではまずコンテナ運用を前提にしています。
