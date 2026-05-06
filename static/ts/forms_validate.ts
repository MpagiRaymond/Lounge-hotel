function attachValidation(form: HTMLFormElement) {
  form.addEventListener("submit", (event) => {
    const requiredFields = Array.from(
      form.querySelectorAll<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(
        "input[required], textarea[required], select[required]",
      ),
    );

    let valid = true;
    for (const field of requiredFields) {
      if (!field.value.trim()) {
        valid = false;
        field.classList.add("is-invalid");
      } else {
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

for (const form of document.querySelectorAll<HTMLFormElement>("[data-lh-validate]")) {
  attachValidation(form);
}
