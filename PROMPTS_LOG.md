# Drape & Co. development prompts

The table uses excerpts of the actual user requests.

| Date (Dhaka) | User prompt | Result |
|---|---|---|
| 2 Dec 2026 | “plan the whole thing first create a markdown file of the plan in the local file” and “I will use Local Docker approach to run the project” | Reviewed the course proposal and drafted a zero-cost project plan. |
| 3 Dec 2026 | “You haven't Planned how to build the Project. It's Frontend, Backend, other things too like it's theme, button, functions, hashing the passwords” | Used the shared planning discussion to specify the interface, routes, Django functions, data model, hashing, and milestones. |
| 3 Dec 2026 | “Now, start building according to the plan. also handle the GIt push, commits etc.” | Initialized Git and built the Docker stack, account flows, catalog, seller controls, and Finder. |
| 3 Dec 2026 | “Create a private repository named drape-and-co” and “Use the certificate only for project tests” | Created the private remote. Configured process-scoped HTTPS verification and a loopback catalog preview. |
| 3 Dec 2026 | “Continue (From where you left)” | Resumed Docker integration, live verification, and the application commits. |
| 3 Dec 2026 | “As per earlier chat you have told everything is fine now check for these” | Audited the functional and non-functional requirements against the running store and identified four missing workflows. |
| 3 Dec 2026 | “Fix the Functions which you have forget earlier to add” | Built the cart, checkout and payment simulator, order tracking, and live buyer–seller messaging. Added the SSLCOMMERZ sandbox adapter and tested it with synthetic responses. |
| 3 Dec 2026 | “We need to make it Dynamic. I am providing you a sample page … Visit the page access all page make the website like that … For the images use the Lungi designs as these websites … DO all the necessary works.” | Used the public shopping and support flows as references. Added PostgreSQL-backed collections, saved items and store pages, with SKU search, filters, sorting and original deep-colour lungi artwork. |

## Demo artwork

The built-in image generator produced two originals. The storefront serves their WebP derivatives from [static/img](static/img/).

**Cover prompt**

> Use case: photorealistic-natural. Landscape editorial photograph for Drape & Co., a Bangladeshi lungi shop. A carefully folded stack of traditional thin, unstitched Bangladeshi cotton lungis, indigo-and-ivory medium checks on top, slate blue pinstripes, olive plaid and faded terracotta checks below. Top cloth drapes with an organic fold over the corner of a weathered golden-brown wooden workbench. Brown plaster wall, a sliver of a textile workshop out of focus, soft directional late afternoon light, rich tactile threads and a quiet editorial aesthetic, premium clothing catalog. Medium close-up, cloth and folds fill the centre frame. Landscape 3:2. No text, no tag, no graphics, no border.

**Catalog photography prompt**

> Use case: product-mockup. Create a perfectly aligned 3-column by 2-row contact sheet of six photorealistic studio product photographs for a premium Bangladeshi lungi fabric catalog. Aspect ratio 3:2, six exact square tiles, absolutely no gaps, no borders, no lettering or labels. Each tile shows ONE neatly folded traditional cotton lungi with a softly draped hem, isolated on warm light neutral cotton-paper studio surface, soft light. Show full folded item centered with air around edges; visual angle gently top-down. Each square has its own backdrop. Upper row from left: (1) deep indigo navy and ivory checked lungi, (2) river blue and ivory narrow striped lungi, (3) terracotta and burgundy checked lungi. Lower row from left: (4) moss green and cream checked lungi, (5) solid charcoal dark grey lungi, (6) sandy beige and cream thin striped lungi. No props, no tags, nothing wrapped in paper, no people, no text. Editorial product still life with detailed woven cloth. Faithful alignment for six equal crops.

### Storefront refresh artwork

The built-in image generator produced the new [campaign](static/img/drape-campaign.webp) and four individual catalog photographs in [static/img](static/img/).

> Use case: photorealistic-natural. Create a wide photographic ecommerce banner for a Bangladeshi lungi boutique, no type. On the RIGHT half and right edge a relaxed Bangladeshi man about 30 wearing a plain off-white short sleeve shirt and a traditional deep peacock-indigo and muted teal plaid woven cotton lungi, tied carefully at the natural waist and visible from mid torso through below knees. A second deep plum-and-rust checked cotton lungi is loosely laid over a stool near him at the far right. A shaded rural veranda with an understated ochre plaster wall, a dark wooden window, and lush Bengal garden out of focus, warm directional late afternoon light. Keep the LEFT 45 percent uncluttered and darker (dark green foliage and deep veranda shade, no bright patches), for large off-white HTML typography overlaid later. A beautiful natural woven pattern, subtle everyday Bangladeshi editorial fashion mood, real fabric scale and drape, not a printed motif. Sharp realistic textile detail, muted forest green and warm neutral commercial color grade, professional photography, wide landscape frame. Absolutely no words, logos, packaging, watermarks, borders or graphics.

> Use case: product-mockup. Original catalog photo for a Bangladeshi lungi store. Studio product photograph of one neatly folded, adult-size traditional Bangladeshi woven cotton lungi with [pattern]. Cotton yarn and a real hem, loosely folded into a substantial rectangle with a single clean overlap showing the edge trim. Keep the whole folded cloth visible at a slight angle, centered, filling roughly 83 percent of a portrait 4:5 crop on a clean matte light oatmeal limestone background. Soft natural directional daylight and a small contact shadow. Design is woven and distinctly visible at thumbnail size. Realistic independent boutique photography, no hands, no other garments, no box or label, no text or logos.

- [Midnight Windowpane](static/img/midnight-grid.webp) used “deep inky indigo ground with narrow pale ice-blue and muted teal lines crossing to form a generous windowpane check, fine rust-trimmed border.”
- [Mulberry Check](static/img/plum-check.webp) used “dark mulberry plum ground crossed with thin cinnamon and rose pinstripes forming a close plaid grid, one narrow solid burgundy border.”
- [Forest Teal Check](static/img/forest-check.webp) used “deep forest teal ground with dark navy broad bands and fine moss-green crossing lines, with a subdued ochre edge.”
- [Copper Pinstripe](static/img/copper-stripe.webp) used “deep charcoal-brown ground with alternating slender burnt copper, warm ecru and reddish brown woven stripes, tiny bands running lengthwise and a woven border.”

### Welcome page and pattern artwork

The follow-up requested a dynamic dropdown, a GIF logo, six pattern segments, and a dynamic welcome page. The logo animates the store's existing loom motif in [GIF format](static/img/drape-logo.gif) and uses a [still image](static/img/drape-logo.png) when reduced motion is enabled. The built-in image generator produced the new slide and product illustrations.

**indigo batik** [WebP](static/img/indigo-batik.webp)

> A commercial 4:5 portrait catalog photograph. One neatly folded traditional Bangladeshi woven cotton lungi, deep indigo wax-resist batik with irregular small ivory rosettes and subtle crackle. Folded into a substantial rectangle, shown completely with one neat overlapping corner on warm limestone. Directional soft light, natural cotton yarn texture, no logos or text, no hands or props.

**antique jacquard** [WebP](static/img/antique-jacquard.webp)

> A commercial 4:5 portrait catalog photograph. One neatly folded traditional Bangladeshi cotton jacquard lungi with a tiny raised woven diamond repeat in antique brass yarn and deep dark blue, finely woven decorative gold and indigo border. Folded into a substantial rectangle, shown completely with one neat overlapping corner on warm limestone. Directional soft light, natural cotton yarn texture, no logos or text, no hands or props.

**river handprint** [WebP](static/img/river-handprint.webp)

> A commercial 4:5 portrait catalog photograph. One neatly folded traditional Bangladeshi cotton lungi with individually hand-printed airy cream leaf and river motifs on deep petrol blue, small natural variation in the edges, a quiet solid woven edge. Folded into a substantial rectangle, shown completely with one neat overlapping corner on warm limestone. Directional soft light, natural cotton yarn texture, no logos or text, no hands or props.

**terracotta block** [WebP](static/img/terracotta-block.webp)

> A commercial 4:5 portrait catalog photograph. One neatly folded traditional Bangladeshi cotton lungi with a regular repeated dark umber and ivory stamp pattern over a burnt terracotta background, workshop hand-carved wood block printing texture, hand-aligned floral geometric stamp edges. Folded into a substantial rectangle, shown completely with one neat overlapping corner on warm limestone. Directional soft light, natural cotton yarn texture, no logos or text, no hands or props.

**printed campaign** [WebP](static/img/printed-campaign.webp)

> Wide 16:9 natural editorial fashion hero photo about Bangladeshi lungi fabric printing. On the right side only, a softly lit traditional Bangladeshi workshop table with richly patterned deep indigo wax-resist cotton lungi cloth and folded terracotta block-printed lungis. One real wooden printing block on the far right, textured details of ink and fibers. The left half is softly shadowed clove-brown plaster and dark out-of-focus textiles, subdued and low contrast for white HTML text later. Warm angled afternoon light, ochre tones, independent Bangladeshi textile boutique. No lettering, no branding, no watermarks. Realistic photograph, no labels or type.

### Model-led welcome lookbook

The follow-up requested hover navigation, a welcome page with seated and standing models, the reference store's lungi segments, and a single animated wordmark. The built-in image generator produced the campaign, collection, and product photographs. The revised [Drape & Co. GIF](static/img/drape-logo.gif) animates the loom and lettering in the same image.

**welcome terrace**

> Photorealistic premium ecommerce hero photograph in a very wide 16:9 landscape frame. A Bangladesh menswear campaign centered on the actual lungi. Two adult Bangladeshi male models in a restored Dhaka courtyard veranda, both positioned in the RIGHT 62% of the frame. One is seated naturally in a low dark-teak chair, wearing a light cream casual shirt and a deep indigo and teal windowpane checked cotton lungi folded at waist with the wrap and hem fully readable. The other stands confidently just behind and right, wearing a pale oatmeal casual shirt and a deep forest green striped cotton lungi tied at waist. They are distinct natural fashion models, warm brown skin, authentic understated personal styling, full seated silhouette and standing body to ankle, fabric texture in a single column wrap, never trousers. The LEFT 37% has dark forest green and charcoal plaster, muted shadows and unobtrusive negative space for live HTML headline. Editorial northern light through an arcade, warm sandstone floor, subtly imperfect limewash, forest green, amber wood, indigo, commercial photograph at 45mm, detailed tactile fabric. No words, badges, graphics, logos or watermark. Original composition.

[Generated WebP](static/img/welcome-terrace.webp)

**welcome courtyard**

> Create a wide 16:9 photorealistic Bangladeshi menswear storefront campaign still. An adult Bangladeshi male model in his late twenties positioned at the RIGHT 65–80% of frame is giving a relaxed three-quarter standing pose near a teak doorway, looking off camera, with one hand on the wooden frame. He wears a muted ivory open-collar shirt and a deep indigo wax-resist batik cotton lungi with small cream rosettes and subtle crackle, tied at the waist and visible down to his ankles. Authentic Bangladeshi wrap-around lungi, soft folds and one tube opening, no trousers. At left, a wide expanse of shaded cocoa and forest-toned wall with no distracting objects leaves room for white overlay text. A diagonal wash of light and restrained decorative terracotta floor, warm midday tones. Full-length fashion editorial, real skin and fabric, independent premium local brand feeling. No words, logos, badges, or watermark.

[Generated WebP](static/img/welcome-courtyard.webp)

**welcome studio**

> Create a wide 16:9 photorealistic Bangladeshi menswear lookbook landing banner. On the RIGHT side only, an adult Bangladeshi male model sits loosely on a low sandstone plinth, gesturing naturally with one hand, in an ivory cotton shirt and deep charcoal plain cotton lungi. A standing friend in a soft sage shirt and deep ink navy solid lungi leans casually beside him near the right edge. Both are photographed full-length with soft ankle-level lungi hems in view, naturally draped waist-knot tubular wraps, no trousers. Wardrobe contrasts with a cream-brown plaster courtyard and muted rattan, natural late afternoon light. The LEFT 38% is shaded olive-grey plaster in uncluttered negative space, low brightness for white HTML type. Independent fashion campaign, tactile material, no text, no logos, no watermark.

[Generated WebP](static/img/welcome-studio.webp)

**lookbook print batik**

> Original photorealistic independent Bangladeshi menswear editorial for a 4:5 vertical ecommerce collection panel. Full-length Bangladeshi adult male model standing in a sunlit teal-green courtyard, one arm relaxed along a charcoal wooden door, warm natural brown skin and polished casual style. Ivory Cuban-collar shirt and indigo cotton wax-resist batik lungi wrapped and secured at waist in a single ankle-length tube; small irregular blocky cream rosettes and subtle wax crackle visible. Warm stone floor, light shadow, natural footwear. Keep face, waist and lungi hem within safe margins and center subject. No text, logo, or watermark.

[Generated WebP](static/img/lookbook-print-batik.webp)

**lookbook solid**

> Original photorealistic 4:5 vertical portrait for a contemporary Bangladeshi lungi label. Two adult Bangladeshi male fashion models: one in a loose ecru shirt seated casually on a dark teak bench wearing a single-colour deep charcoal cotton lungi; the second standing off centre in a sand shirt wearing a completely solid slate-blue lungi. Both garments true wrap-around ankle-length loin garment, linen texture, no trousers, no decorative pattern, full hems visible. Cream limewash wall, muted moss shadows, understated late afternoon daylight, authentic relaxed poses. No lettering, logo or watermark.

[Generated WebP](static/img/lookbook-solid.webp)

**lookbook stripe check**

> Original photorealistic 4:5 vertical campaign photograph for a Bangladeshi lint-free cotton lungi boutique. Two adult Bangladeshi male models on a shaded veranda, one sitting on a simple wooden chair wearing a cream shirt and deep teal windowpane checked wrap-around cotton lungi, one standing in a muted ink shirt and dark navy lungi with fine ivory stripes. True folded tube at waist, ankle hems and patterns clearly readable, no trousers. Deep green background and honey afternoon side light, editorial but lived-in, face and fabric fully in frame. No text, no logos, no watermark.

[Generated WebP](static/img/lookbook-stripe-check.webp)

**lookbook dobby jacquard**

> Original photorealistic 4:5 portrait campaign for a Bangladeshi woven lungi brand. Full body Bangladeshi male fashion model posing with one hand gently holding the drape of a rich antique-brass and indigo cotton jacquard lungi, tied at waist and running to ankles. Small woven diamonds and a narrow patterned border in contrasting yarn, textured actual fabric, a darker dove-grey tailored cotton shirt. He stands by a polished lime-plaster arch and distinct brickwork in an understated Dhaka interior with natural side lighting. No trousers, no logos or text.

[Generated WebP](static/img/lookbook-dobby-jacquard.webp)

**lookbook hand painted**

> Original 4:5 vertical photo for a Bangladeshi fashion catalogue. A Bangladeshi adult male model sits casually on a low indoor wooden ledge in hazy afternoon daylight with a soft beige open-collar shirt and a deep blue cotton lungi worn properly from waist to ankles. Loosely hand-painted cream and seafoam brushwork: airy leaves with individual strokes, uneven painterly spacing, flowing brush marks clearly visible on the wrinkled woven cloth. Dark olive limewashed wall and natural sandals. Keep knees, face, waist and garment hem visible, no trousers, no words, no logos, no watermark.

[Generated WebP](static/img/lookbook-hand-painted.webp)

**lookbook block print**

> Original model-led 4:5 vertical fashion photograph. One standing full-length adult Bangladeshi male model at three-quarter angle with relaxed hands, light tan shirt, wearing a terracotta brown hand block-printed cotton lungi, ankle-length tubular garment tied at waist. The wood-block stamped umber and cream geometric floral motif repeats visibly with slight registration variations. Warm clay floor and muted forest shadows from a slatted teak screen, realistic textile fibers and natural face. Keep top of head and cloth hem in frame, relaxed editorial feeling. No trousers, no text, logo or watermark.

[Generated WebP](static/img/lookbook-block-print.webp)

**indigo dobby**

> 4:5 boutique product-only photo of a traditional Bangladesh cotton dobby lungi folded in a generous rectangle on a single warm cream stone background. Dark indigo with tiny evenly spaced raised pale blue squares created by short woven floats, small neat terracotta yarn border, simple tightly folded corner exposing weave. Soft natural daylight and shadow, crisp fine real textile detail. Cloth only, no person, no words, no logo, no labels.

[Generated WebP](static/img/indigo-dobby.webp)

**teal brushwork**

> 4:5 boutique product-only photograph showing one neatly folded Bangladeshi cotton lungi on a pale oatmeal background. Deep blue-green ground and distinct cream flowing hand-painted leaf brushstrokes, real brushstroke variation and edges, airy asymmetrical hand-painted artwork and fine fabric texture, one neat hem folded over. Subject fills 80 percent centered, a detail-rich soft daylight studio photo, no labels, no text, no watermark.

[Generated WebP](static/img/teal-brushwork.webp)

### Two-model portraits and continuous wordmark

The follow-up requested distinct faces in the two-model photographs and a continuous logo wiggle. The built-in image generator edited the four photographs. The [single GIF](static/img/drape-logo.gif) rocks the loom and lettering together on a continuous loop.

[welcome terrace](static/img/welcome-terrace.webp)

> Edit target: the supplied wide Drape & Co. veranda campaign photo. Correct the duplicated-looking casting by replacing ONLY the head and hair of the standing man at the far right in the beige shirt, with arms crossed and a green striped lungi. Give him a clearly distinct original face: a 50-year-old Bangladeshi man with a broad square face, close-cropped salt-and-pepper hair, noticeable gray temples, no beard or moustache, and subtle natural smile lines. Keep his head angle, eye line and natural complexion consistent with the exposed skin and scene lighting. Leave the seated younger man with dark wavy hair and a full beard unchanged. Preserve the exact positions, clothes, lungi patterns and drape, bodies, crossed arms, veranda and left negative space. Match the existing photographic color grade and 16:9 aspect ratio. The two men must be immediately distinguishable. Do not add any text, logos, borders, people or accessories.

[welcome studio](static/img/welcome-studio.webp)

> Edit target: the supplied wide Drape & Co. sandstone courtyard photo. Replace ONLY the head and hair of the seated man in the ivory shirt with a new, clearly different original face. Make him a young adult Bangladeshi man in his early twenties with an open round face, a close buzz cut, smooth clean-shaven cheeks, and a dimpled smile. Keep his head turned up toward the standing man, and match his visible neck and hands in skin tone under the same light. Leave the standing man in sage green with swept hair and beard unchanged. Retain both exact poses and clothing, gestures, the charcoal and navy solid lungis, floor, shadows, walls, composition and 16:9 framing with left negative space. The visible differences in haircut, age, face shape, and facial hair must be clear on a web-sized image. No text, logos or new people.

[lookbook solid](static/img/lookbook-solid.webp)

> Edit target: the supplied vertical Drape & Co. Solid collection photo. Change ONLY the face and hair of the man seated on the bench on the left, wearing the ivory shirt and a charcoal lungi. Cast an obviously different original Bangladeshi man around age 48 with a longer narrow face, defined cheekbones, straight dark hair with gray at the temples in a crisp side part, a short moustache with clean-shaven cheeks, and neat rectangular dark prescription glasses. Keep his relaxed posture, head orientation and overall natural complexion. Keep the younger standing model in tan with wavy dark hair, full beard and blue lungi exactly as photographed. Preserve the seat, outfits, full visible hems, sunlight, leaf shadows, composition and original 4:5 portrait shape. Photorealistic. No text, logo or watermark.

[lookbook stripe check](static/img/lookbook-stripe-check.webp)

> Edit target: the supplied vertical Drape & Co. Stripe & Check collection photo. Replace ONLY the head and hair of the standing man in a dark button-up shirt and navy pinstriped lungi on the right. Create a clearly different original Bangladeshi face: late thirties, wide cheeks and strong square jaw, very closely shaved head, and a thick neatly shaped moustache with the cheeks and jaw clean-shaven. His calm direct gaze and skin tone should match the existing posture and natural lighting. Leave the seated model with wavy dark hair and a beard unchanged. Preserve the seated and standing poses, hands, shirts, check and stripe patterns, full clothing hems, veranda greenery, colors and 4:5 framing. No other edits, new lettering, or watermarks. The two original individuals must read as unmistakably different people.

### Welcome landing and alternate product views

The follow-up requested a welcome landing before the storefront home, new model photos, additional views of each design, and smoother page transitions. The built-in image generator made three model photos and one four-view sheet for each of the sixteen catalog designs.

[arrival atelier](static/img/arrival-atelier.webp)

> Original photorealistic fashion campaign photograph for an independent Bangladeshi lungi boutique. Wide horizontal composition close to 4:3 with comfortable breathing room on all sides for web cropping. Three-quarter to full-length view of two distinct Bangladeshi male models wearing true waist-wrapped, tubular ankle-length lungis, with the hems and folds visible. At center-left, a younger lean man in his late twenties with a short curly crop, warm skin and clean-shaven cheeks is standing by a low teak bench, in a cream relaxed shirt and a deep moss and indigo checked lungi. At right, a mature man in his fifties with a square face, short gray temples, neatly trimmed moustache and a subtly different face is seated relaxed on the bench, wearing a quiet biscuit-toned shirt and a copper pinstriped lungi. An airy Dhaka textile studio with subdued olive green plaster, warm teak and stone, gently directional daylight, calm composed body language, authentic unbranded wardrobe, natural faces and skin texture. Photograph both as different individuals. Their distinctive lungis are the focus. No text or logos, framing must keep faces and lower garment distinct, premium candid editorial.

[arrival courtyard](static/img/arrival-courtyard.webp)

> An original photorealistic full-length fashion editorial for a modern Bangladeshi lungi label, in a wide horizontal 4:3 web campaign crop with space above and below. A young Bangladeshi adult male model with a round face, warm medium brown skin, tightly cropped dark hair and a clean-shaven look walks calmly through a sandstone-and-cream Dhaka courtyard, looking off camera. He wears an unstarched oyster cotton shirt and deep indigo wax-resist cotton lungi patterned with small cream rosettes, wrapped neatly at his waist in a traditional single draping column with a sweeping soft diagonal fold and hem clearly visible. No trousers. Teak posts, faint plant shadows, mild afternoon sun, warm stone and dark teal-brown color grade, realistic fashion photography. Keep body and garment centered. No text, no lettering, no brand, no watermark.

[arrival riverside](static/img/arrival-riverside.webp)

> Original photorealistic crop-safe horizontal 4:3 premium local menswear campaign photograph of a mature Bangladeshi male model with close gray hair, small round glasses, warm complexion and distinctive longer angular face, casually sitting upright on an old teak veranda bench by a river in Bangladesh, one elbow lightly resting on the arm. Sandy linen shirt and an understated charcoal solid lungi, single cotton wrap at the waist flowing to near the ankles and hem clearly visible in a relaxed seated posture. Soft river light bouncing onto weathered green and russet railings, muted forest green leaves, faint pale river in the distance, barefoot traditional setting tastefully styled, high-quality visual texture, natural scale, model center with space above and below in the frame. No text, no logos, no watermark, no trousers.

Each product sheet used the existing main catalog photo as its reference. Its four panels were saved as individual WebPs in [the gallery asset directory](static/img/gallery/).

> Use the supplied folded lungi photo as the exact fabric and design reference. Render new product photographs featuring that same cloth, a traditional rectangular Bangladeshi lungi. A 2 by 2 contact sheet with FOUR distinct product photographs. The whole contact sheet is a portrait 4:5 rectangle, with exactly four equal 4:5 rectangular tiles separated ONLY at the exact halfway width and height, edge to edge with NO gutter, text, outlines or shadows between tiles. Each tile has its own matte warm limestone backdrop and soft natural daylight. Top left: one unfolded portion laid flat, full length diagonal composition with recognizable longest hem visible. Top right: one large loose drape hanging over a small warm limestone plinth so the existing stripe, check or pattern curves naturally. Bottom left: one close-up side-lit crop of the actual woven texture and a hem. Bottom right: one neatly folded piece viewed from a distinct low three-quarter angle with the fold and edge prominently visible. Different camera positions and textile poses in each quadrant. Match the original garment colors, spacing, scale of pattern and borders accurately. Do not add motifs, additional cloth, logos, letters, packaging, people or accessories. Clear exact 2 by 2 alignment because tiles must be separable for a web gallery.

Each sheet used this additional fabric guidance.

- **indigo check** Deep navy ground, broad evenly spaced cream grid with narrow twin threads. Preserve the wide indigo squares and the crossing sets of cream lines.
- **moss check** Moss green and warm ivory gingham with large alternating green, sage and ivory squares.
- **clay check** Burgundy and cinnamon cloth with an evenly spaced plaid grid, broad rust bands and thin reddish cream rules.
- **river stripe** Fine vertical alternating river blue, sky blue, tan-white and ivory lines. Narrow longitudinal stripes throughout.
- **sand stripe** Warm sand beige and ivory. Many narrow evenly spaced longitudinal cream lines, very low contrast.
- **charcoal plain** Uniform flat, neutral charcoal gray cotton. Solid, unprinted, no bands, no stripes, no added trim.
- **midnight grid** Midnight navy wide windowpane with narrow ice blue and muted teal intersecting lines, fine rust line at the edge.
- **plum check** Dark wine plum cloth with a closely spaced gridded cinnamon and muted rose plaid and a narrow burgundy edge.
- **forest check** Deep forest green wide navy grid bands with slender muted green crossing lines and narrow copper-ochre border.
- **copper stripe** Dark brown coffee ground with longitudinal burnt copper, fawn, and very fine pale stripes. No horizontal grid.
- **indigo batik** Dark deep indigo wax-resist body, small irregular ivory rosettes, fine crackle and a modest woven ivory-and-indigo border.
- **antique jacquard** Very dark warm brown with an extremely fine antique brass woven diamond texture and navy and gold decorative border.
- **river handprint** Deep petrol blue with fine ivory river landscape and leafy branches in airy hand-printed strokes.
- **terracotta block** Burnt orange and brown ground with the same small evenly repeated ivory-and-umber floral geometric wood-block stamps and patterned border.
- **indigo dobby** Indigo with widely spaced small pale blue raised woven squares and slim rust trim.
- **teal brushwork** Very deep teal cotton with bold cream botanical leaves and arcing painterly stems in widely spaced handmade brushstrokes. Preserve the original motif scale.

### Expanded catalog photography

The built-in image generator produced one six-panel source sheet for each new catalog design. The five shopping views are served from [product images](static/img/) and [galleries](static/img/gallery/). The flat sixth panels are [try-on swatches](static/img/try-on/).

Each request used this prompt followed by its design line.

> Use case: product-mockup. Create a photorealistic studio product photography contact sheet of one ORIGINAL Bangladeshi cotton lungi. Drape & Co. catalogue style: warm cream sandstone brown paper set, soft directional window light, traditional woven or printed cotton clearly textured, quiet editorial lighting and true colour. The textile is the only product, no hands or person. Exactly six photographs in an edge-to-edge regular grid of TWO equal columns and THREE equal rows, portrait canvas aspect 2:3. Straight panel boundaries at exactly 50% width and 33.33% and 66.67% height. No gaps, outlines, margins, montage overlaps, text, labels, watermark or logo. Each cell must be independently usable with its own uninterrupted background and the same exact textile pattern, scale, colour and end border.
> Top left: primary catalog image, tidy single thick fold at a soft three-quarter angle, leave neutral background around all sides. Top right: open full rectangular piece laid flat, view from high above at a slight diagonal, visible corners, cloth stays inside safe margins. Middle left: fabric draped in broad natural folds over a small simple low sandstone block, garment hem clearly visible. Middle right: closer angled view of the weave or print, light revealing the real fibers. Bottom left: alternate folded photograph from a distinctly different side and angle, hem detail visible. Bottom right: entirely flat overhead sample of this very same textile, with fabric covering every pixel in the cell including corners, accurate colour and pattern, smooth even light, straight weave vertical/horizontal, no background or props. Keep broad safe side margins in the five photographic panels for a vertical crop. Use original motifs, never copy brand assets.

- **Saffron Vine Batik** Warm saffron-ochre cotton with small dark-brown curling vine repeats, delicate cream wax-resist veining and a thin dark ochre hem band.
- **Jade Ripple Batik** Medium jade-green cotton with pale mist-green fine rippling horizontal wax-resist wave repeats and two narrow jade and cream hem lines.
- **Indigo Star Batik** Inky indigo cotton with a widely spaced cream eight-point star repeat, faint batik resist crackle and a narrow double cream line near the hem.
- **Plum Petal Batik** Soft dark plum cotton with small dusty blush petal clusters and hairline irregular wax veining, plus a low-contrast plum border.
- **Ivory Fern Print** Warm ivory cotton printed with a neat repeat of very small dark indigo fern sprigs, with a pair of narrow navy lines near the end.
- **Natural Ecru Solid** A uniform single shade of warm natural ivory ecru cotton with faint woven slub and a same-colour stitched hem. No stripes, prints, checks, metallic threads or contrasting border.
- **Slate Blue Solid** A uniform medium slate blue-gray cotton, matte with visible fine plain weave and a same-colour stitched hem. Entire textile is plain, no pattern, bands or contrasting border.
- **Oxide Brown Solid** A uniform warm oxide red-brown on soft matte cotton with tiny visible cotton fibers and matching red-brown hem. Single-colour plain cloth throughout, no borders or stripe.
- **River Sage Solid** A single uniform medium-light sage green subdued with gray, plain-weave matte cotton, soft bends and a matching sage stitch hem. No contrasting stripe, logos or printed pattern.
- **Ink Navy Solid** A single uniform deep ink navy with a very subtle blue cast, matte soft cotton and matching blue thread overcast edge. No stripes, contrast trim or printed marks.
- **Olive Pin Dobby** Muted olive cotton with very small raised warm flax pin-dash dots woven in a neat staggered dobby repeat, finished with two fine tone-on-tone lines.
- **Mist Diamond Dobby** Cool mist blue-gray cotton with tiny raised off-white diamond dots, very sparse, woven into the fabric rather than printed, with a fine pale blue hem.
- **Burgundy Vine Jacquard** Deep burgundy jacquard cotton with a muted dusty copper-red raised interlocking vine lattice visibly woven into the fabric and a narrow intricately woven end border.
- **Peacock Tile Jacquard** Dark peacock teal cotton jacquard with small muted gold and cobalt angular tile motifs woven into the cloth, and a narrow dark teal/ochre geometric end band.
- **Stone Herringbone Jacquard** Mushroom stone taupe cotton with tonal sand and medium grey woven herringbone chevrons, visible shallow relief and a matching woven hem. The chevrons sit in the cloth, never printed.
- **Reed Field Hand Printed** Dark muted green cotton with loosely spaced hand-printed warm sand reeds and quiet irregular stroke edges. Natural variation and generous background gaps, no repeated border ornaments.
- **River Shoal Hand Printed** Deep slate-blue cotton with small bone-coloured fish silhouettes in loose hand-printed shoals, irregular spacing, soft ink edges and a plain woven hem.
- **Coral Fan Hand Printed** Muted dusty coral cotton with rice-paper ivory open fan shapes hand printed in softly irregular groupings and thin natural ink edges. Dark coral selvedge only.
- **Clay Palm Hand Printed** Warm cinnamon clay cotton with charcoal hand-printed narrow palm fronds, balanced negative space, tiny uneven characteristic screen-ink edges, tone clay hem.
- **Limewash Seed Hand Printed** Limewash ivory cotton with open medium-size dusty indigo line drawings of seed heads hand-printed with subtly broken, organic edges and widely spaced repeats.
- **Raven Star Block Print** Nearly black raven charcoal cotton with regular bone four-point star stamps, slightly imperfect hand carved wooden block registration, and a narrow matching bone and charcoal star end band.
- **Marigold Diamond Block Print** Rich marigold ochre cotton with rows of small cream geometric diamond woodblock stamps, visible soft porous ink texture and a cream-lined end band.
- **Garnet Tulip Block Print** Dark garnet cranberry cotton with small cream tulip woodblock motifs and dark ink-blue dots in a regular alternating repeat, and a narrow cream geometric edge band.
- **Sage Lotus Block Print** Muted medium sage green cotton with a regular repeating traditional cream lotus woodblock impression, softly irregular stamped edges, and a darker sage and cream geometric hem band.
- **Ink Paisley Block Print** Smoky indigo-blue cotton with small pale clay hand-carved paisley stamps in neat rows, irregular ink small details, and a patterned clay-coloured end band.
- **Obsidian Copper Check** Blackened graphite cotton yarn-dyed in a large windowpane check made of extra-fine dull copper and slate threads, with a fine graphite hem.
- **Ink Plum Stripe** Deep ink plum cotton woven with fine lengthwise wine burgundy and very muted pale oyster pinstripes, soft matte surface, matching plum end border.
- **Night Olive Check** Very dark moss-olive cotton crossed in medium tonal olive and muted cedar yarn-dyed checks, soft pale touches at the intersections, understated olive hem.
- **Prussian Blue Check** Deep Prussian navy-blue cotton with narrow double dusty-aqua grid lines, offset fine muted ink pin lines and a narrow self-colour hem.
- **Espresso Gold Stripe** Deep espresso brown woven cotton with widely spaced cream hairline stripes lengthwise, narrower antique gold pinstripes on either side, and a subdued gold end line.
