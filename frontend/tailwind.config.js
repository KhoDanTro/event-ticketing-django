/** Cấu hình Tailwind: quét class trong template và trong Python (widget attrs của form). */
module.exports = {
  content: [
    "../**/templates/**/*.html",
    "../templates/**/*.html",
    "../**/forms.py",
  ],
  theme: { extend: {} },
  plugins: [require("@tailwindcss/typography")],
};
