// Small progressive enhancements. The app works without JavaScript.
(function () {
  // Store the browser's timezone on the registration form so times display correctly.
  var tz = document.getElementById("timezone");
  if (tz && window.Intl) {
    try { tz.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch (e) {}
  }

  // Ask before destructive actions.
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) event.preventDefault();
    });
  });

  // Show a notice and prevent double submits during large uploads.
  document.querySelectorAll("form[data-upload-form]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var note = form.querySelector("[data-upload-note]");
      if (note) note.classList.remove("hidden");
      var button = form.querySelector("button[type=submit]");
      if (button) { button.disabled = true; button.textContent = "Uploading…"; }
    });
  });

  // Refresh pages that show in-progress uploads so status changes appear on their own.
  var refresh = document.querySelector("[data-autorefresh]");
  if (refresh) {
    var seconds = parseInt(refresh.getAttribute("data-autorefresh"), 10) || 15;
    setTimeout(function () { window.location.reload(); }, seconds * 1000);
  }
})();
