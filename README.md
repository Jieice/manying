![漫影 Manying，本地漫剧创作台](docs/images/cover.png)

**漫影** 把一段剧情变成可编辑的镜头。选好人物图，写下动作和对白，在自己的 Windows 电脑上预演、出片。

[安装与配置](docs/guide.md) · [先试一镜](docs/guide.md#先做一个单镜预演) · [版本对比](docs/guide.md#对比两个版本)

## 实际生成样片

点击封面或片名，进入放映室观看完整短片。

| [听雨](https://jieice.github.io/manying/#rain) · 国漫悬疑 | [归航](https://jieice.github.io/manying/#signal) · 手绘夜景 |
| :---: | :---: |
| [![播放《听雨》](docs/images/play-rain.jpg)](https://jieice.github.io/manying/#rain) | [![播放《归航》](docs/images/play-signal.jpg)](https://jieice.github.io/manying/#signal) |
| **[落叶](https://jieice.github.io/manying/#leaves) · 动作快剪** | **[你的新帽子](https://jieice.github.io/manying/#hat) · 日常对白** |
| [![播放《落叶》](docs/images/play-leaves.jpg)](https://jieice.github.io/manying/#leaves) | [![播放《你的新帽子》](docs/images/play-hat.jpg)](https://jieice.github.io/manying/#hat) |

## 三行剧情，三个镜头

> 【远景】@阿澄 站在海边的站台上，风吹起红围巾。
>
> 【近景】@阿澄 回过头，轻声说：“还好，赶上了。”
>
> 【切镜，远景】@阿澄 望着末班车缓缓进站。

![在写剧情窗口绑定阿澄，右侧预览分镜和台词](docs/images/writer.png)

## 看片界面与版本对比

点时间线跳到第二镜，左右对照预演和成片。想改某个动作，回到「编辑分镜」勾选单镜重做。

![末班车看片页，双屏对比、剪辑时间线和三张分镜缩略图](docs/images/screening.png)

*《末班车》使用原创插画和测试片段演示操作，截图来自实际界面。*

## 在本机启动

Windows · Python 3.13 · Tkinter

~~~powershell
python -m pip install -r requirements.txt
python desk.py
~~~

首次可跳过引擎设置。单图静帧预演需 FFmpeg 和 ffprobe，动态生成另需 ComfyUI、节点和模型。[查看完整指南](docs/guide.md)
