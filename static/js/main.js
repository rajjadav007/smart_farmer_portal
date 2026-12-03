// Global JavaScript for Smart Farmer Support and Crop Advisory Portal

document.addEventListener("DOMContentLoaded", () => {
    // Toggle password visibility for inputs with [data-toggle-password]
    document.querySelectorAll("[data-toggle-password]").forEach((btn) => {
        btn.addEventListener("click", () => {
            const targetId = btn.getAttribute("data-toggle-password");
            const input = document.getElementById(targetId);
            if (!input) return;
            const isPassword = input.type === "password";
            input.type = isPassword ? "text" : "password";
            const icon = btn.querySelector("i");
            if (icon) {
                icon.className = isPassword ? "bi bi-eye-slash" : "bi bi-eye";
            }
        });
    });

    // Client-side confirm password match check on registration/staff forms
    const confirmInput = document.getElementById("confirm_password");
    const passwordInput = document.getElementById("password");
    if (confirmInput && passwordInput) {
        const validateMatch = () => {
            if (confirmInput.value && confirmInput.value !== passwordInput.value) {
                confirmInput.setCustomValidity("Passwords do not match.");
            } else {
                confirmInput.setCustomValidity("");
            }
        };
        passwordInput.addEventListener("input", validateMatch);
        confirmInput.addEventListener("input", validateMatch);
    }

    // Bootstrap form validation styling
    document.querySelectorAll(".needs-validation").forEach((form) => {
        form.addEventListener("submit", (event) => {
            if (!form.checkValidity()) {
                event.preventDefault();
                event.stopPropagation();
            }
            form.classList.add("was-validated");
        });
    });

    // Language selector (en / kn structure ready for future translations)
    const langSelect = document.getElementById("languageSelector");
    if (langSelect) {
        const savedLang = localStorage.getItem("sfp_lang") || "en";
        langSelect.value = savedLang;
        document.documentElement.lang = savedLang;
        langSelect.addEventListener("change", () => {
            const lang = langSelect.value;
            localStorage.setItem("sfp_lang", lang);
            document.documentElement.lang = lang;
        });
    }

    // Crop form: expected harvest date must not be before sowing date
    const sowingInput = document.getElementById("sowing_date");
    const harvestInput = document.getElementById("expected_harvest_date");
    if (sowingInput && harvestInput) {
        const validateDates = () => {
            if (sowingInput.value && harvestInput.value && harvestInput.value < sowingInput.value) {
                harvestInput.setCustomValidity("Expected harvest date cannot be before sowing date.");
            } else {
                harvestInput.setCustomValidity("");
            }
        };
        sowingInput.addEventListener("input", validateDates);
        harvestInput.addEventListener("input", validateDates);
    }

    // Advisory form: valid_until must not be before valid_from
    const validFromInput = document.getElementById("valid_from");
    const validUntilInput = document.getElementById("valid_until");
    if (validFromInput && validUntilInput) {
        const validateAdvisoryDates = () => {
            if (validFromInput.value && validUntilInput.value && validUntilInput.value < validFromInput.value) {
                validUntilInput.setCustomValidity("Valid-until date must be on or after valid-from date.");
            } else {
                validUntilInput.setCustomValidity("");
            }
        };
        validFromInput.addEventListener("input", validateAdvisoryDates);
        validUntilInput.addEventListener("input", validateAdvisoryDates);
    }
});
