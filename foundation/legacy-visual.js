/* Only adds decorative images to existing view nodes. Does not wrap or change legacy functions. */
(function(){"use strict";if(!window.LBVisual)return;const v=window.LBVisual;let queued=false;
function attach(node,key){if(!node||node.dataset.lbArt===key)return;const old=node.querySelector(":scope > .lb-visual-banner");if(old)old.remove();node.dataset.lbArt=key;node.prepend(v.image(key,"lb-visual-banner",node.classList.contains("hero")))}
function scan(){queued=false;const hero=document.querySelector("#hero-wrap .hero");if(hero){const active=document.querySelector(".ev-tab.on");attach(hero,v.sport(active?.dataset.id||hero.querySelector(".hero-nm")?.textContent))}
document.querySelectorAll(".prox-hd").forEach(n=>attach(n,v.sport(n.querySelector(".prox-nm")?.textContent)));
document.querySelectorAll(".ev-card[data-evid]").forEach(n=>attach(n.querySelector(".ev-hd"),v.sport(n.dataset.evid)))}
function schedule(){if(!queued){queued=true;requestAnimationFrame(scan)}}
scan();for(const id of ["hero-wrap","s-bolsa","grid-act"]){const root=document.getElementById(id);if(root)new MutationObserver(schedule).observe(root,{childList:true,subtree:true})}
})();