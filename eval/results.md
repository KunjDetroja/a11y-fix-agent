# Evaluation on demo-site (2026-12-06)

| Provider | Fix groups verified | Answers correct | In-scope violations before -> after | New rule types after | Time |
| --- | --- | --- | --- | --- | --- |
| mock | 21/23 | 10/18 | 29 -> 2 | none | 8.1s |
| ollama:gemma3:4b | 22/24 | 15/18 | 29 -> 2 | none | 152.0s |
| ollama:qwen2.5:3b | 21/23 | 14/18 | 29 -> 2 | none | 104.6s |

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
| index.html | image-alt | `nw-mark.svg` | Northwind logo | yes |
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
| product.html | label | `name="qty"` | Shirt quantity | yes |
| product.html | button-name | `data-step="-1"` | Select shirt size | no |
| product.html | button-name | `data-step="1"` | needs_human: 'Choose shirt size S M L' copies a list of option values; na | no |
| product.html | label | `name="f_7"` | Write your message on a card | yes |
| product.html | button-name | `fav` | Save to favourites | yes |

## ollama:qwen2.5:3b

| Page | Rule | Element | Result | Correct |
| --- | --- | --- | --- | --- |
| index.html | button-name | `search-toggle` | Search toggle | yes |
| index.html | button-name | `open-bag` | Open bag | yes |
| index.html | image-alt | `nw-mark.svg` | Northwind Threads logo for navigation or branding purposes | yes |
| index.html | image-alt | `prod-1043` | New Linen camp-collar shirt 45 GBP Natural undyed flax link to product.html | yes |
| index.html | image-alt | `prod-2210` | needs_human: alt text has 25 words; use at most 12 and do not copy the pa | no |
| index.html | image-alt | `prod-3307` | Merino wool scarf design detail (decorative image, not alt text for decorative image content). | yes |
| index.html | image-alt | `divider.svg` | alt="" | yes |
| index.html | select-name | `id="sort"` | Sort by price or newness | yes |
| index.html | link-name | `instagram` | Follow us on Instagram | yes |
| index.html | html-has-lang | `<html` | en | yes |
| product.html | document-title | `<html` | Linen camp-collar shirt - Northwind Threads | yes |
| product.html | image-alt | `prod-1043` | needs_human: alt text has 24 words; use at most 12 and do not copy the pa | no |
| product.html | select-name | `name="size"` | Size selection | yes |
| product.html | label | `name="qty"` | Select quantity | yes |
| product.html | button-name | `data-step="-1"` | Previous step | no |
| product.html | button-name | `data-step="1"` | Continue shopping | no |
| product.html | label | `name="f_7"` | Enter message | yes |
| product.html | button-name | `fav` | Save to favourites | yes |
