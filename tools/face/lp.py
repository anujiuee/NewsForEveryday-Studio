import numpy as np, cv2, time
from scipy.spatial.transform import Rotation
from fp_common import *
class LP:
    def __init__(s):
        s.fe=sess('live_portrait_feature_extractor.onnx'); s.me=sess('live_portrait_motion_extractor.onnx')
        s.gen=sess('live_portrait_generator_fp32.onnx'); s.st=sess('live_portrait_stitcher.onnx')
    @staticmethod
    def prep(c): return (c[...,::-1].astype(np.float32)/255.0).transpose(2,0,1)[None]
    def setup(s,crop256):
        x=s.prep(crop256); s.fv=s.fe.run(None,{'input':x})[0]
        p,y,r,sc,t,e,mp=s.me.run(None,{'input':x}); s.m=dict(pitch=float(np.ravel(p)[0]),yaw=float(np.ravel(y)[0]),roll=float(np.ravel(r)[0]),scale=sc,t=t,exp=e,mp=mp)
        s.kp_src=s.kp(0,0,0,np.zeros_like(e))
        return s.m
    def R(s,p,y,r): return Rotation.from_euler('xyz',[p,y,r],degrees=True).as_matrix().astype(np.float32)
    def kp(s,dp,dy,dr,dexp):
        m=s.m; R=s.R(m['pitch']+dp,m['yaw']+dy,m['roll']+dr)
        return (m['scale']*(m['mp']@R.T+m['exp']+dexp)+m['t']).astype(np.float32)
    def render(s,dp=0,dy=0,dr=0,dexp=None,order=0,stitch=True):
        dexp=np.zeros_like(s.m['exp']) if dexp is None else dexp
        kd=s.kp(dp,dy,dr,dexp)
        if stitch: kd=s.st.run(None,{'target':kd,'source':s.kp_src})[0].astype(np.float32)
        feeds={'feature_volume':s.fv,'source':kd,'target':s.kp_src} if order==0 else {'feature_volume':s.fv,'source':s.kp_src,'target':kd}
        o=s.gen.run(None,feeds)[0][0].transpose(1,2,0)
        return (np.clip(o,0,1)*255)[...,::-1].astype(np.uint8)
