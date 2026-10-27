"""One bounded offline recognition job; JSON in/out, isolated dependencies."""
import contextlib
import json
import os
import sys

os.environ['HF_HUB_OFFLINE']='1'
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'


def recognize(job):
    if job['kind']=='image':
        from PIL import Image, ImageOps
        from rapidocr_onnxruntime import RapidOCR
        import numpy as np
        Image.MAX_IMAGE_PIXELS=job['max_image_pixels']
        with Image.open(job['path']) as image:
            if image.width*image.height>job['max_image_pixels']:raise ValueError('image_too_large')
            if getattr(image,'n_frames',1)>1:raise ValueError('animated_image')
            image=ImageOps.exif_transpose(image).convert('RGB')
            width,height=image.size
            # OCR boxes reference the correctly oriented display image.
            result,_=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1)(np.array(image)[:,:,::-1])
        lines=[{'box':[[float(x),float(y)] for x,y in box],'text':str(text),'confidence':round(float(score),4)} for box,text,score in (result or [])]
        text='\n'.join(x['text'] for x in lines)
        return {'engine':'rapidocr_onnxruntime','kind':'image','width':width,'height':height,'lines':lines[:400],'text':text[:8000],'truncated':len(text)>8000 or len(lines)>400}
    import av
    import numpy as np
    from faster_whisper import WhisperModel
    samples=[];count=0
    # Decode a bounded audio stream before Whisper; do not decode unlimited media.
    with av.open(job['path']) as container:
        if not container.streams.audio:raise ValueError('no_audio')
        stream=container.streams.audio[0]
        resampler=av.AudioResampler(format='s16',layout='mono',rate=16000)
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunk=out.to_ndarray().flatten();count+=len(chunk)
                if count>16000*job['max_audio_seconds']:raise ValueError('audio_too_long')
                samples.append(chunk)
        for out in resampler.resample(None):
            chunk=out.to_ndarray().flatten();count+=len(chunk)
            if count>16000*job['max_audio_seconds']:raise ValueError('audio_too_long')
            samples.append(chunk)
    if not samples:raise ValueError('no_audio')
    audio=np.concatenate(samples).astype(np.float32)/32768
    model=WhisperModel(job['model'],device='cpu',compute_type='int8',cpu_threads=4,local_files_only=True)
    segments,info=model.transcribe(audio,language='zh',initial_prompt='以下是简体中文的护理记录。饮水量、进食比例、活动时长、情绪观察。',beam_size=3,temperature=0,condition_on_previous_text=False,vad_filter=True)
    rows=[{'start':round(s.start,2),'end':round(s.end,2),'text':s.text.strip(),'avg_logprob':round(s.avg_logprob,3),'no_speech_probability':round(s.no_speech_prob,3)} for s in segments]
    text='\n'.join(s['text'] for s in rows)
    return {'engine':'faster-whisper/base/int8','kind':'audio','language':info.language,'duration_seconds':round(len(audio)/16000,2),'segments':rows,'text':text[:8000],'truncated':len(text)>8000}


if __name__=='__main__':
    try:
        job=json.load(sys.stdin)
        with contextlib.redirect_stdout(sys.stderr):result=recognize(job)
        print(json.dumps({'ok':True,'result':result},ensure_ascii=False))
    except Exception as error:
        code=str(error) if isinstance(error,ValueError) and str(error) in {'no_audio','audio_too_long','image_too_large','animated_image'} else 'recognition_failed'
        print(json.dumps({'ok':False,'error_code':code}))
        sys.exit(1)
