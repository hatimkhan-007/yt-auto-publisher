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

  // "Generate with AI": fill title, description and tags from the project and file name.
  var aiButton = document.querySelector("[data-ai-generate]");
  if (aiButton) {
    var aiForm = aiButton.closest("form");
    var aiStatus = document.querySelector("[data-ai-status]");
    var csrf = aiForm.querySelector("input[name=csrf_token]");
    aiButton.addEventListener("click", function () {
      var field = function (name) { var el = aiForm.elements[name]; return el ? el.value : ""; };
      var fileInput = aiForm.elements["video"];
      var filename = fileInput && fileInput.files && fileInput.files[0] ? fileInput.files[0].name : "";
      var label = aiButton.textContent;
      aiButton.disabled = true; aiButton.textContent = "Generating…";
      if (aiStatus) aiStatus.textContent = "";
      fetch(aiButton.getAttribute("data-ai-url"), {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRFToken": csrf ? csrf.value : ""},
        body: JSON.stringify({project_id: field("project_id"), title: field("title"),
                              description: field("description"), filename: filename})
      }).then(function (r) { return r.json().then(function (d) { return {ok: r.ok, d: d}; }); })
        .then(function (res) {
          if (!res.ok) throw new Error(res.d.error || "Generation failed.");
          aiForm.elements["title"].value = res.d.title;
          aiForm.elements["description"].value = res.d.description;
          aiForm.elements["tags"].value = res.d.tags;
          if (aiStatus) aiStatus.textContent = "Done. Review and edit before saving.";
        })
        .catch(function (err) { if (aiStatus) aiStatus.textContent = err.message || "Generation failed."; })
        .finally(function () { aiButton.disabled = false; aiButton.textContent = label; });
    });
  }

  // Refresh pages that show in-progress uploads so status changes appear on their own.
  var refresh = document.querySelector("[data-autorefresh]");
  if (refresh) {
    var seconds = parseInt(refresh.getAttribute("data-autorefresh"), 10) || 15;
    setTimeout(function () { window.location.reload(); }, seconds * 1000);
  }
})();
