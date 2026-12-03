# Website (stage 3) requirements from the owner

- Embed this video on the site (exact snippet, keep the responsive 16:9 wrapper):

```html
<div style="position: relative; padding-bottom: 56.25%; height: 0;"><iframe id="js_video_iframe" src="https://jumpshare.com/embed/c9jme5LdQaBkE6gMDidQ" frameborder="0" webkitallowfullscreen mozallowfullscreen allowfullscreen style="position: absolute; top: 0; left: 0; width: 100%; height: 100%;"></iframe></div>
```
- After deploy, check the iframe actually renders (a CSP header could block it).

- Map page: besides one dot per station, show an India heatmap of current AQI (intensity by AQI value) so the whole country reads at a glance.
