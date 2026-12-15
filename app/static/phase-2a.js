const commercialDialog = document.getElementById("commercial-research-dialog");
const commercialFrame = document.getElementById("commercial-research-frame");
const commercialLauncher = document.getElementById("commercial-research-open");

commercialLauncher.addEventListener("click", () => {
  if (!commercialFrame.hasAttribute("src")) {
    commercialFrame.src = "/api/commercial/admin/research-3x3";
  }
  commercialDialog.showModal();
});
commercialDialog.addEventListener("close", () => commercialLauncher.focus());
