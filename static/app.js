(function () {
    "use strict";

    var themeBtn = document.getElementById("themeToggle");
    if (themeBtn) {
        themeBtn.addEventListener("click", function () {
            var root = document.documentElement;
            var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
            root.setAttribute("data-theme", next);
            try {
                localStorage.setItem("campus-theme", next);
            } catch (e) {}
        });
    }

    var alertClose = document.querySelector(".alert-close");
    if (alertClose) {
        alertClose.addEventListener("click", function () {
            var box = alertClose.closest(".alert");
            if (box) box.remove();
        });
    }

    document.querySelectorAll("input[data-uppercase]").forEach(function (input) {
        input.addEventListener("input", function () {
            var cleaned = input.value.replace(/[^a-zA-Z]/g, "").slice(0, 1).toUpperCase();
            if (input.value !== cleaned) input.value = cleaned;
        });
    });

    document.querySelectorAll("input[data-digits-only]").forEach(function (input) {
        input.addEventListener("input", function () {
            var max = parseInt(input.getAttribute("maxlength") || "0", 10);
            var cleaned = input.value.replace(/\D/g, "");
            if (max > 0) cleaned = cleaned.slice(0, max);
            if (input.value !== cleaned) input.value = cleaned;
        });
    });

    var form = document.querySelector(".panel form.form-grid");
    if (form) {
        form.addEventListener("submit", function () {
            var btn = form.querySelector('button[type="submit"]');
            if (btn && !btn.disabled) {
                btn.disabled = true;
                btn.textContent = "Saving...";
            }
        });
    }

    document.querySelectorAll("form[data-confirm]").forEach(function (confirmForm) {
        confirmForm.addEventListener("submit", function (event) {
            var msg = confirmForm.getAttribute("data-confirm") || "Are you sure?";
            if (!window.confirm(msg)) {
                event.preventDefault();
            }
        });
    });
})();
