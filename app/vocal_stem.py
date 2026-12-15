"""在独立的本机音频环境里运行，仅读取已安装的分离模型。"""
import os
from pathlib import Path
import sys

MODEL = 'model_bs_roformer_ep_317_sdr_12.9755.ckpt'


def separate(source, dest, models):
    source,dest,models=source.resolve(),dest.resolve(),models.resolve()
    os.chdir(dest)
    os.environ['CUDA_VISIBLE_DEVICES'] = '-1'
    import torch
    import soundfile as sf
    import numpy as np
    from audio_separator.separator import Separator
    torch.set_num_threads(min(4, torch.get_num_threads()))

    class LocalSeparator(Separator):
        def download_file_if_not_exists(self, url, output_path):
            if not Path(output_path).is_file():
                raise FileNotFoundError(Path(output_path).name)

    # 该模型按八秒一窗推理。短对白补足一窗即可，导出时去掉末尾填充。
    info=sf.info(str(source))
    short=info.frames<=info.samplerate*8
    if short:
        audio,rate=sf.read(str(source),always_2d=True)
        source=dest/'padded.wav'
        sf.write(str(source),np.pad(audio,((0,8*rate-len(audio)),(0,0))),rate)
    engine = LocalSeparator(output_dir=str(dest), model_file_dir=str(models), output_format='WAV',
                            sample_rate=44100, use_autocast=False, use_soundfile=True,
                            mdxc_params=dict(override_model_segment_size=False, batch_size=1,
                                             overlap=8 if short else 1, pitch_shift=0))
    engine.load_model(model_filename=MODEL)
    engine.separate(str(source), custom_output_names={'Vocals': 'vocals', 'Instrumental': 'background'})
    if short:
        voice=dest/'vocals.wav'
        data,rate=sf.read(str(voice),always_2d=True)
        sf.write(str(voice),data[:round(info.frames*rate/info.samplerate)],rate)


if __name__ == '__main__':
    separate(*map(Path, sys.argv[1:]))
