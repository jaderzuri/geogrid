const commercialDialog = document.getElementById("commercial-research-dialog");
const commercialFrame = document.getElementById("commercial-research-frame");
const commercialLauncher = document.getElementById("commercial-research-open");

function sendResearchContext() {
  const businessId = Number(document.getElementById("bizSelect").value) || null;
  const values = document.getElementById("keywords").value.split("\n");
  const keywords = [...new Map(values.map((value) => value.trim().normalize("NFC"))
    .filter(Boolean).map((value) => [value.toLocaleLowerCase("pt-BR"), value])).values()];
  commercialFrame.contentWindow.postMessage({
    type: "geogrid-research-context", businessId, keywords,
  }, location.origin);
}

commercialFrame.addEventListener("load", sendResearchContext);
commercialLauncher.addEventListener("click", () => {
  if (!commercialFrame.hasAttribute("src")) {
    commercialFrame.src = "/api/commercial/admin/research-3x3";
  }
  commercialDialog.showModal();
  sendResearchContext();
});
commercialDialog.addEventListener("close", () => commercialLauncher.focus());
