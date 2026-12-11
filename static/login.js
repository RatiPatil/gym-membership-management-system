const visibility = document.querySelector("#show-password");
const password = document.querySelector("#password");

visibility.addEventListener("change", () => {
    password.type = visibility.checked ? "text" : "password";
});
visibility.closest("label").hidden = false;
