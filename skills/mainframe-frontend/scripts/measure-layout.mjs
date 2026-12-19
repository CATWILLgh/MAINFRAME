// Pass directly to a browser harness's locator.evaluate. Keep this function
// self-contained and return only measurements, never page strings.
export function measureLayout(root) {
  const doc = root.ownerDocument;
  const page = doc.documentElement;
  const walker = doc.createTreeWalker(root, 1); // SHOW_ELEMENT
  const controls = new Map();
  const typeSizes = new Set();
  function collect(node) {
    const box = node.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const style = doc.defaultView.getComputedStyle(node);
    if (style.visibility !== "visible") return;
    typeSizes.add(Number.parseFloat(style.fontSize));
    const role = node.matches("[role=button]") ? "button" : node.localName;
    controls.get(role)?.add(Math.round(box.height));
  }
  for (const tag of ["button", "input", "select", "textarea"]) controls.set(tag, new Set());
  let node = root;
  for (let visited = 0; node && visited < 500; visited++) {
    collect(node);
    node = walker.nextNode();
  }
  const sorted = values => [...values].sort((a, b) => a - b);
  return {
    viewport: [doc.defaultView.innerWidth, doc.defaultView.innerHeight],
    pageOverflow: Math.max(0, page.scrollWidth - page.clientWidth),
    regionOverflow: Math.max(0, root.scrollWidth - root.clientWidth),
    controlHeights: Object.fromEntries([...controls].map(([key, values]) => [key, sorted(values)])),
    fontSizes: sorted(typeSizes),
    partial: node !== null,
  };
}
