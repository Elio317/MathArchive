import io
from PIL import Image
NO="DEMO_UNAVAILABLE"
ORDER=("知识体验","巩固新知","课后作业")
BODY=480.075
INDENT=24.907
RIGHT=537.675
def stem(data):
    """Use the complete official image. DPI only determines physical size."""
    with Image.open(io.BytesIO(data)) as image:
        dpi = image.info.get("dpi", (0, 0))[0]
        return image.width, image.height, dpi if dpi>0 else 96
