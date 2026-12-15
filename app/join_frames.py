"""只改动接拍处的六帧画面，不改变时码和原声。"""
import numpy as np


def align(anchor, target, t, cv2):
    # 只在缩小的亮度平面估计运动，采样始终用原画幅，避免重影和高清降采样。
    h,w=anchor[0].shape
    size=(min(w,640),round(h*min(w,640)/w))
    a,b=[cv2.resize(p[0],size,interpolation=cv2.INTER_AREA) for p in (anchor,target)]
    flow=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    ab,ba=flow.calc(a,b,None),flow.calc(b,a,None)
    for x,y in zip(anchor,target):
        rows,cols=x.shape
        grid=np.indices((rows,cols),np.float32)[::-1].transpose(1,2,0)
        scale=np.array([cols/size[0],rows/size[1]],np.float32)
        def warp(image,field,weight):
            coords=grid-cv2.resize(field,(cols,rows))*scale*weight
            return cv2.remap(image,coords,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        yield cv2.addWeighted(warp(x,ab,t),1-t,warp(y,ba,1-t),t,0).tobytes()


def bridge(previous,current,last,size,geometry,path):
    from edit import FF,run
    try:
        import cv2
    except ImportError:
        cv2=None
    w,h=size
    def planes(video,start,count):
        graph=f'{geometry}setsar=1,fps=24,trim=start_frame={start}:end_frame={start+count},setpts=PTS-STARTPTS,format=yuv420p'
        buf=run([FF,'-v','error','-i',video,'-an','-vf',graph,'-f','rawvideo','-'],path.parent)
        for raw in np.frombuffer(buf,np.uint8).reshape(count,w*h*3//2):
            y,u,v=np.split(raw,[w*h,w*h*5//4])
            yield y.reshape(h,w),u.reshape(h//2,w//2),v.reshape(h//2,w//2)
    anchor=next(planes(previous,last,1))
    with path.open('wb') as out:
        out.writelines(p.tobytes() for p in anchor)
        for n,target in enumerate(planes(current,1,5),1):
            if cv2 is None:
                out.writelines(np.rint((a.astype(float)*(6-n)+b.astype(float)*n)/6).astype('u1').tobytes()
                               for a,b in zip(anchor,target))
            else:out.writelines(align(anchor,target,n/6,cv2))
