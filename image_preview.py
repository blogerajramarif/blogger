#!/usr/bin/env python3
"""Safe test: real AI images + thumbnails into previews/ (no Blogger access, no posts)."""
import visuals
from pathlib import Path
out = Path(__file__).parent / "previews"; out.mkdir(exist_ok=True)
jobs = [("eb", "glowing shield over two overlapping insurance documents and a flowing arrow, healthcare technology concept art", "Who gets billed first? 5 payer-order mistakes", "WRONG PAYER, DENIED CLAIM", "en"),
        ("edu", "an empty wooden school desk with a lone school bag in warm golden light, Pakistani classroom, symbolic concept art", "", "اسکول جا رہے ہیں، سیکھ کیا رہے ہیں؟", "ur"),
        ("edu", "students seen from behind walking toward a bright doorway at sunrise, hopeful concept art", "", "52% CAN READ. THE REST?", "en")]
for i, (pal, prompt, _t, head, lang) in enumerate(jobs):
    im, src = visuals.ai_image(prompt, 100 + i, pal)
    print(i, "source:", src, "urdu ok:" , visuals.can_render_urdu())
    im.save(out / f"raw-{i}.jpg", quality=85)
    visuals.make_thumbnail(im, head, lang, "Preview", "Brand", pal).save(out / f"thumb-{i}-{src}.jpg", quality=88)

# hosting test: commit one small image to images/ and prove it is publicly reachable
paths = visuals.save_images([("hosting-test", visuals.generated_art(5, "eb").resize((640, 360)))])
print("HOSTED:", visuals.publish_images(paths))
