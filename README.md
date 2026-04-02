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
docker compose -f compose.yaml build
```

このビルドで実行される内容:

- ROS 2 Humble ベースイメージ取得
- OpenCV / cv_bridge / colcon の導入
- `src/` のコピー
- `colcon build --symlink-install`

### 4. ノードを起動

```bash
docker compose -f compose.yaml up
```

バックグラウンドで起動する場合:

```bash
docker compose -f compose.yaml up -d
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
docker compose -f compose.yaml down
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
