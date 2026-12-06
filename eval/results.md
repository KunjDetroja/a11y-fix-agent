# Evaluation on demo-site (2026-12-06)

| Provider | Fix groups verified | Answers correct | In-scope violations before -> after | New rule types after | Time |
| --- | --- | --- | --- | --- | --- |
| mock | 21/23 | 10/18 | 29 -> 2 | none | 8.0s |
| ollama:gemma3:4b | 23/24 | 15/18 | 29 -> 1 | none | 153.2s |
| ollama:qwen2.5:3b | 21/23 | 14/18 | 29 -> 2 | none | 105.8s |
| gemini:gemini-3.5-flash-lite | 22/24 | 15/18 | 29 -> 2 | none | 80.7s |

## mock

| Page | Rule | Element | Result | Correct |
| --- | --- | --- | --- | --- |
| index.html | button-name | `search-toggle` | Search | yes |
| index.html | button-name | `open-bag` | Shopping bag | yes |
| index.html | image-alt | `nw-mark.svg` | Nw mark | no |
| index.html | image-alt | `prod-1043` | Prod 1043 | no |
| index.html | image-alt | `prod-2210` | Prod 2210 | no |
| index.html | image-alt | `prod-3307` | Prod 3307 | no |
| index.html | image-alt | `divider.svg` | alt="" | yes |
| index.html | select-name | `id="sort"` | Sort by | yes |
| index.html | link-name | `instagram` | Instagram | yes |
| index.html | html-has-lang | `<html` | en | yes |
| product.html | document-title | `<html` | Linen camp-collar shirt | yes |
| product.html | image-alt | `prod-1043` | Prod 1043 | no |
| product.html | select-name | `name="size"` | Size | yes |
| product.html | label | `name="qty"` | Quantity | yes |
| product.html | button-name | `data-step="-1"` | needs_human: the rule-based baseline has no second idea | no |
| product.html | button-name | `data-step="1"` | needs_human: the rule-based baseline has no second idea | no |
| product.html | label | `name="f_7"` | F 7 | no |
| product.html | button-name | `fav` | Save to favourites | yes |

## ollama:gemma3:4b

| Page | Rule | Element | Result | Correct |
| --- | --- | --- | --- | --- |
| index.html | button-name | `search-toggle` | Search New Arrivals | yes |
| index.html | button-name | `open-bag` | Open shopping bag | yes |
| index.html | image-alt | `nw-mark.svg` | Northwind brand mark | yes |
| index.html | image-alt | `prod-1043` | needs_human: this image is the only content of a link, so it is not decor | no |
| index.html | image-alt | `prod-2210` | alt="" | yes |
| index.html | image-alt | `prod-3307` | alt="" | yes |
| index.html | image-alt | `divider.svg` | alt="" | yes |
| index.html | select-name | `id="sort"` | Sort by price or date | yes |
| index.html | link-name | `instagram` | Follow us on Instagram | yes |
| index.html | html-has-lang | `<html` | en | yes |
| product.html | document-title | `<html` | Linen Shirt - Northwind Clothing | yes |
| product.html | image-alt | `prod-1043` | alt="" | yes |
| product.html | select-name | `name="size"` | Choose shirt size | yes |
| product.html | label | `name="qty"` | Shirt quantity 1 to 10 | yes |
| product.html | button-name | `data-step="-1"` | Select shirt size | no |
| product.html | button-name | `data-step="1"` | Choose a size | no |
| product.html | label | `name="f_7"` | Write your message on a card | yes |
| product.html | button-name | `fav` | Save to favourites | yes |

## ollama:qwen2.5:3b

| Page | Rule | Element | Result | Correct |
| --- | --- | --- | --- | --- |
| index.html | button-name | `search-toggle` | Search toggle | yes |
| index.html | button-name | `open-bag` | Open bag | yes |
| index.html | image-alt | `nw-mark.svg` | Northwind Threads logo for navigation or branding purposes | yes |
| index.html | image-alt | `prod-1043` | New Linen shirt 45 GBP Natural undyed flax link to product page | yes |
| index.html | image-alt | `prod-2210` | Indigo denim work jacket details (buttons, fabric texture, buttons detail, etc.) | yes |
| index.html | image-alt | `prod-3307` | needs_human: alt text has 27 words; use at most 12 and do not copy the pa | no |
| index.html | image-alt | `divider.svg` | alt="" | yes |
| index.html | select-name | `id="sort"` | Sort by price or newness | yes |
| index.html | link-name | `instagram` | Follow us on Instagram | yes |
| index.html | html-has-lang | `<html` | en | yes |
| product.html | document-title | `<html` | Linen camp-collar shirt - Northwind Clothing | yes |
| product.html | image-alt | `prod-1043` | needs_human: alt text has 26 words; use at most 12 and do not copy the pa | no |
| product.html | select-name | `name="size"` | Size selection | yes |
| product.html | label | `name="qty"` | Quantity | yes |
| product.html | button-name | `data-step="-1"` | Previous step | no |
| product.html | button-name | `data-step="1"` | Continue shopping | no |
| product.html | label | `name="f_7"` | Enter message | yes |
| product.html | button-name | `fav` | Save to favourites | yes |

## gemini:gemini-3.5-flash-lite

| Page | Rule | Element | Result | Correct |
| --- | --- | --- | --- | --- |
| index.html | button-name | `search-toggle` | Search | yes |
| index.html | button-name | `open-bag` | Shopping bag | yes |
| index.html | image-alt | `nw-mark.svg` | Northwind Threads home | yes |
| index.html | image-alt | `prod-1043` | needs_human: the alt text repeats the text next to the image; describe wh | no |
| index.html | image-alt | `prod-2210` | Blue t-shirt with yellow stitching down the back | no |
| index.html | image-alt | `prod-3307` | Merino wool scarf | yes |
| index.html | image-alt | `divider.svg` | alt="" | yes |
| index.html | select-name | `id="sort"` | Sort products | yes |
| index.html | link-name | `instagram` | Instagram | yes |
| index.html | html-has-lang | `<html` | en | yes |
| product.html | document-title | `<html` | Linen camp-collar shirt - Northwind Threads | yes |
| product.html | image-alt | `prod-1043` | needs_human: the alt text repeats the text next to the image; describe wh | no |
| product.html | select-name | `name="size"` | Choose a size | yes |
| product.html | label | `name="qty"` | Quantity | yes |
| product.html | button-name | `data-step="-1"` | Decrease quantity | yes |
| product.html | button-name | `data-step="1"` | Increase quantity | yes |
| product.html | label | `name="f_7"` | Gift message | yes |
| product.html | button-name | `fav` | Save to favourites | yes |
