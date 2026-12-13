# Vendored libmpv2 (patched)

This is a vendored copy of the [libmpv2](https://crates.io/crates/libmpv2)
crate v7.0.1 (LGPL-2.1, see LICENSE), with one fix:

**`mpv_opengl_fbo.internal_format`**: upstream's `FBO` struct omitted the
`internal_format` field of the C struct, so mpv read whatever heap word
followed the allocation as the texture format — intermittently rendering
black or squashed video when rendering into an FBO. The vendored copy adds
the field, marks the struct `#[repr(C)]`, and adds
`RenderContext::render_with_format()`.

Everything else is unmodified upstream code. If upstream fixes this, drop
this directory and go back to the crates.io dependency.
