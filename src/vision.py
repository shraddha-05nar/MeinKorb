"""OpenCV document detection, perspective correction and OCR; Pillow fallback."""
import hashlib, io, os, shutil, subprocess
from pathlib import Path
import numpy as np
from PIL import Image, ImageOps, ImageFilter
try:
    import cv2
except ImportError:
    cv2=None
MAX_PIXELS=25_000_000
Image.MAX_IMAGE_PIXELS=MAX_PIXELS
def decode(data,filename):
    if len(data)>15*1024*1024: raise ValueError("File exceeds 15 MB")
    if filename.lower().endswith(".pdf") or data.startswith(b"%PDF"):
        import fitz
        with fitz.open(stream=data,filetype="pdf") as doc:
            if len(doc)>5: raise ValueError("Maximum 5 PDF pages")
            result=[]
            for page in doc:
                zoom=min(2.0,2400/max(page.rect.width,page.rect.height))
                p=page.get_pixmap(matrix=fitz.Matrix(zoom,zoom),alpha=False)
                result.append(Image.frombytes("RGB",(p.width,p.height),p.samples))
            return result
    with Image.open(io.BytesIO(data)) as im:
        if im.width*im.height>MAX_PIXELS: raise ValueError("Maximum 25 megapixels")
        return [ImageOps.exif_transpose(im).convert("RGB")]
def receipt_quad(image):
    if cv2 is None: return None
    gray=cv2.cvtColor(np.array(image),cv2.COLOR_RGB2GRAY)
    edges=cv2.Canny(cv2.GaussianBlur(gray,(5,5),0),50,150)
    closed=cv2.morphologyEx(edges,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    contours,_=cv2.findContours(closed,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    for c in sorted(contours,key=cv2.contourArea,reverse=True):
        area=cv2.contourArea(c)
        if area<gray.size*.15: continue
        q=cv2.approxPolyDP(c,.02*cv2.arcLength(c,True),True)
        if len(q)==4 and cv2.isContourConvex(q): return q.reshape(4,2).astype(np.float32)
    return None
def straighten(image):
    q=receipt_quad(image)
    if q is None: return image,False
    sums=q.sum(axis=1);diffs=np.diff(q,axis=1).ravel()
    ids=[sums.argmin(),diffs.argmin(),sums.argmax(),diffs.argmax()]
    if len(set(ids))!=4: return image,False
    tl,tr,br,bl=q[ids]
    w=int(max(np.linalg.norm(tr-tl),np.linalg.norm(br-bl)));h=int(max(np.linalg.norm(bl-tl),np.linalg.norm(br-tr)))
    if min(w,h)<30 or w*h>MAX_PIXELS: return image,False
    dst=np.float32([[0,0],[w-1,0],[w-1,h-1],[0,h-1]])
    return Image.fromarray(cv2.warpPerspective(np.array(image),cv2.getPerspectiveTransform(q[ids],dst),(w,h))),True
def variants(image,crop=None,rotate=0,auto=True):
    image=image.copy()
    if crop:
        if len(crop)!=4 or not all(0<=x<=1 for x in crop) or crop[2]<=crop[0] or crop[3]<=crop[1]: raise ValueError("Invalid crop bounds")
        image=image.crop(tuple(round(v*s) for v,s in zip(crop,[image.width,image.height]*2)))
    if rotate: image=image.rotate(-rotate,expand=True,fillcolor="white")
    image.thumbnail((2400,2400))
    flat,found=straighten(image) if auto else (image,False)
    gray=ImageOps.grayscale(flat)
    fixed=gray.point(lambda x:255 if x>=179 else 0)
    if cv2 is not None:
        adaptive=Image.fromarray(cv2.adaptiveThreshold(np.array(gray),255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY,31,10))
    else:
        blur=np.asarray(gray.filter(ImageFilter.GaussianBlur(8)),dtype=np.int16)
        adaptive=Image.fromarray(np.where(np.asarray(gray,dtype=np.int16)>blur-10,255,0).astype(np.uint8))
    return {"original":image,"straightened":flat,"gray":gray,"fixed":fixed,"adaptive":adaptive},found
def executable():
    windows=Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    return os.environ.get("TESSERACT_CMD") or shutil.which("tesseract") or (str(windows) if windows.exists() else None)
def available_languages():
    exe=executable()
    if not exe: return []
    p=subprocess.run([exe,"--list-langs"],capture_output=True,text=True,timeout=10)
    return [x.strip() for x in p.stdout.splitlines()[1:] if x.strip()]
def read_text(image,lang="deu+eng",psm=6):
    exe=executable()
    if not exe: raise RuntimeError("Install Tesseract OCR; see README")
    available=available_languages()
    chosen="+".join(x for x in lang.split("+") if x in available)
    if not chosen: raise RuntimeError("Requested OCR languages are unavailable")
    b=io.BytesIO();image.save(b,format="PNG")
    p=subprocess.run([exe,"stdin","stdout","-l",chosen,"--psm",str(psm)],input=b.getvalue(),capture_output=True,timeout=90)
    if p.returncode: raise RuntimeError("Tesseract could not read image")
    return p.stdout.decode("utf-8",errors="replace"),chosen
def scan(data,filename,method="adaptive",lang="deu+eng",rotate=0,crop=None,auto=True):
    from .receipt import parse
    import time
    start=time.monotonic();texts=[];corrected=[];used=""
    for im in decode(data,filename):
        v,found=variants(im,crop,rotate,auto)
        if method not in v:raise ValueError("Unknown preprocessing")
        text,used=read_text(v[method],lang);texts.append(text);corrected.append(found)
    r=parse("\n".join(texts),source=f"ocr:{method}:{used}",digest=hashlib.sha256(data).hexdigest())
    meta={"seconds":round(time.monotonic()-start,3),"languages":used,"requested_languages":lang,"perspective_corrected":corrected,"opencv":cv2 is not None,"pages":len(texts)}
    return r,meta
