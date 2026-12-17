/* Inline errors for lead forms. Empty and space-padded values are rejected
   before the browser submits. The server repeats the same check. */
(function () {
  var EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  var TEXT = /^(?=\S)(?=.*\S$)(?=.*\p{L}).+$/u;

  function labelFor(input) {
    var node = input.id ? document.querySelector('label[for="' + input.id + '"]') : null;
    var text = node ? node.textContent : input.getAttribute("aria-label") || "This field";
    return text.replace(/\s+/g, " ").replace(/\s*\(optional\)\s*/i, "").trim();
  }

  function message(input) {
    if (!input || input.type === "hidden" || input.name === "website") return "";
    if (input.hidden || input.disabled) return "";
    var value = input.value;
    var label = labelFor(input);
    if (input.required && String(value).trim() === "") return label + " is required.";
    if (value !== "" && value !== value.trim()) return label + " cannot start or end with a space.";
    if (input.tagName === "SELECT") return "";
    if (value === "") return "";
    if ((input.type === "email" || input.name === "email" || input.name === "email_address") && !EMAIL.test(value)) {
      return "Email looks invalid.";
    }
    if (input.pattern) {
      try {
        var re = new RegExp("^(?:" + input.pattern + ")$", "u");
        if (!re.test(value)) return label + " looks invalid.";
      } catch (e) {
        if (!TEXT.test(value)) return label + " looks invalid.";
      }
    }
    return "";
  }

  function show(input, msg) {
    var id = input.getAttribute("aria-describedby");
    var err = id ? document.getElementById(id) : null;
    if (!err) return;
    err.hidden = !msg;
    err.textContent = msg || "";
    if (msg) input.setAttribute("aria-invalid", "true");
    else input.removeAttribute("aria-invalid");
  }

  function fields(form) {
    return form.querySelectorAll("input, select, textarea");
  }

  function invalidFields(form) {
    var bad = [];
    fields(form).forEach(function (input) {
      var msg = message(input);
      show(input, msg);
      if (msg) bad.push(input);
    });
    return bad;
  }

  document.addEventListener("submit", function (ev) {
    var form = ev.target;
    if (!form || !form.classList || !form.classList.contains("cap-form")) return;
    var bad = invalidFields(form);
    if (!bad.length) return;
    ev.preventDefault();
    ev.stopImmediatePropagation();
    bad[0].focus();
  }, true);

  document.addEventListener("invalid", function (ev) {
    var input = ev.target;
    var form = input && input.form;
    if (!form || !form.classList.contains("cap-form")) return;
    ev.preventDefault();
    show(input, message(input) || (labelFor(input) + " is required."));
  }, true);

  document.addEventListener("input", function (ev) {
    var input = ev.target;
    var form = input && input.form;
    if (!form || !form.classList.contains("cap-form")) return;
    if (!input.getAttribute("aria-invalid")) return;
    show(input, message(input));
  });
})();
