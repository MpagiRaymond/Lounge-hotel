"use strict";
function attachValidation(form) {
    form.addEventListener("submit", (event) => {
        const requiredFields = Array.from(form.querySelectorAll("input[required], textarea[required], select[required]"));
        let valid = true;
        for (const field of requiredFields) {
            if (!field.value.trim()) {
                valid = false;
                field.classList.add("is-invalid");
            }
            else {
                field.classList.remove("is-invalid");
            }
        }
        if (!valid) {
            event.preventDefault();
            form.classList.add("shake");
            setTimeout(() => form.classList.remove("shake"), 400);
        }
    });
}
for (const form of document.querySelectorAll("[data-lh-validate]")) {
    attachValidation(form);
}
