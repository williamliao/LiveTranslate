// Shared defaults and validation; no external dependencies.
const APPEARANCE_DEFAULTS = Object.freeze({mode:'dual',font:22,bottom:12,width:80,opacity:35,duration:6});
function normalizeAppearance(value) {
    const v = value && typeof value === 'object' ? value : {};
    const a = {...APPEARANCE_DEFAULTS};
    if (['dual','zh','ja'].includes(v.mode)) a.mode=v.mode;
    for (const [key,min,max] of [['font',14,40],['bottom',3,40],['width',40,95],['opacity',0,100],['duration',3,15]]) {
        if (typeof v[key]==='number' && Number.isFinite(v[key])) a[key]=Math.min(max,Math.max(min,Math.round(v[key])));
    }
    return a;
}
