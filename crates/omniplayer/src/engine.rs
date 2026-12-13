//! libmpv engine: playback + OpenGL render API into an egui paint callback.
//!
//! Video is rendered by mpv into our own FBO/texture sized to the egui video
//! rect, then composited as a textured quad. That keeps video and UI in one
//! window on Windows/macOS/Linux with correct aspect handling by mpv itself.

use eframe::egui;
use eframe::egui_glow;
use eframe::glow::{self, HasContext as _};
use libmpv2::render::{OpenGLInitParams, RenderContext, RenderParam, RenderParamApiType};
use libmpv2::Mpv;
use std::ffi::{c_char, c_void, CString};
use std::sync::{Arc, Mutex};

/// Resolves OpenGL function pointers for mpv on each platform.
///
/// mpv does not link GL itself; it asks us for every function by name.
/// - Linux: `eglGetProcAddress` / `glXGetProcAddressARB`, direct dlsym fallback
/// - Windows: `wglGetProcAddress`, direct `opengl32.dll` fallback (GL 1.1)
/// - macOS: direct dlsym from the OpenGL framework
pub struct ProcLoader {
    _libs: Vec<libloading::Library>,
    get_proc: Option<unsafe extern "C" fn(*const c_char) -> *mut c_void>,
}

impl ProcLoader {
    fn new() -> Self {
        let candidates: &[&str] = if cfg!(target_os = "windows") {
            &["opengl32.dll"]
        } else if cfg!(target_os = "macos") {
            &[
                "/System/Library/Frameworks/OpenGL.framework/OpenGL",
                "libEGL.dylib",
            ]
        } else {
            &["libEGL.so.1", "libGL.so.1", "libOpenGL.so.0"]
        };
        let mut libs = Vec::new();
        for name in candidates {
            if let Ok(lib) = unsafe { libloading::Library::new(name) } {
                libs.push(lib);
            }
        }
        let mut get_proc = None;
        for lib in &libs {
            for sym in [
                "eglGetProcAddress",
                "glXGetProcAddressARB",
                "glXGetProcAddress",
                "wglGetProcAddress",
            ] {
                if let Ok(f) = unsafe {
                    lib.get::<unsafe extern "C" fn(*const c_char) -> *mut c_void>(sym.as_bytes())
                } {
                    get_proc = Some(*f);
                    break;
                }
            }
            if get_proc.is_some() {
                break;
            }
        }
        Self {
            _libs: libs,
            get_proc,
        }
    }

    fn resolve(&self, name: &str) -> *mut c_void {
        if let Ok(cname) = CString::new(name) {
            if let Some(get_proc) = self.get_proc {
                let ptr = unsafe { get_proc(cname.as_ptr()) };
                // wglGetProcAddress returns small sentinel values on failure.
                if !ptr.is_null() && (ptr as usize) > 0x1000 {
                    return ptr;
                }
            }
            for lib in &self._libs {
                if let Ok(sym) = unsafe { lib.get::<*mut c_void>(name.as_bytes()) } {
                    let ptr = *sym;
                    if !ptr.is_null() {
                        return ptr;
                    }
                }
            }
        }
        std::ptr::null_mut()
    }
}

fn mpv_get_proc_address(loader: &&'static ProcLoader, name: &str) -> *mut c_void {
    loader.resolve(name)
}

struct GlSurface {
    fbo: glow::Framebuffer,
    texture: glow::Texture,
    depth_stencil: glow::Renderbuffer,
    program: glow::Program,
    vao: glow::VertexArray,
    vbo: glow::Buffer,
    width: i32,
    height: i32,
    has_frame: bool,
}

const QUAD_VS: &str = r#"#version 330 core
layout(location = 0) in vec2 a_pos;
layout(location = 1) in vec2 a_uv;
out vec2 v_uv;
void main() {
    v_uv = a_uv;
    gl_Position = vec4(a_pos, 0.0, 1.0);
}"#;

const QUAD_FS: &str = r#"#version 330 core
in vec2 v_uv;
out vec4 frag_color;
uniform sampler2D u_tex;
void main() {
    frag_color = texture(u_tex, v_uv);
}"#;

pub struct Engine {
    // Drop order matters: render context must be freed before the mpv core.
    // `render` is declared first and explicitly taken in Drop.
    render: Option<RenderContext<'static>>,
    pub mpv: Mpv,
    surface: Option<GlSurface>,
    repaint_ctx: Option<egui::Context>,
    pub render_error: Option<String>,
}

// SAFETY: Engine is only ever accessed through Arc<Mutex<Engine>>. libmpv's
// client API is thread-safe; the render context is only used inside the
// paint callback (GL thread) while holding that mutex.
unsafe impl Send for Engine {}
unsafe impl Sync for Engine {}

impl Drop for Engine {
    fn drop(&mut self) {
        // Free the render context while the mpv core is still alive.
        self.render.take();
    }
}

impl Engine {
    pub fn new(hwdec: bool) -> Result<Self, String> {
        let mpv = Mpv::with_initializer(|init| {
            init.set_option("vo", "libmpv")?;
            init.set_option("hwdec", if hwdec { "auto-copy-safe" } else { "no" })?;
            init.set_option("osc", "no")?;
            init.set_option("input-default-bindings", "no")?;
            init.set_option("input-vo-keyboard", "no")?;
            init.set_option("keep-open", "no")?;
            init.set_option("idle", "yes")?;
            init.set_option("screenshot-format", "png")?;
            init.set_option("ytdl", "yes")?;
            init.set_option("terminal", "no")?;
            Ok(())
        })
        .map_err(|e| format!("libmpv init failed: {e:?}"))?;
        let _ = mpv.disable_deprecated_events();
        Ok(Self {
            render: None,
            mpv,
            surface: None,
            repaint_ctx: None,
            render_error: None,
        })
    }

    pub fn set_repaint_ctx(&mut self, ctx: egui::Context) {
        self.repaint_ctx = Some(ctx);
    }

    // -- property helpers (errors are expected when idle; return defaults) --
    pub fn get_f64(&self, name: &str) -> f64 {
        self.mpv.get_property::<f64>(name).unwrap_or(0.0)
    }
    pub fn get_bool(&self, name: &str) -> bool {
        self.mpv.get_property::<bool>(name).unwrap_or(false)
    }
    pub fn get_string(&self, name: &str) -> String {
        self.mpv.get_property::<String>(name).unwrap_or_default()
    }
    pub fn set_f64(&self, name: &str, value: f64) {
        let _ = self.mpv.set_property(name, value);
    }
    pub fn set_bool(&self, name: &str, value: bool) {
        let _ = self.mpv.set_property(name, value);
    }
    pub fn set_i64(&self, name: &str, value: i64) {
        let _ = self.mpv.set_property(name, value);
    }
    pub fn set_str(&self, name: &str, value: &str) {
        let _ = self.mpv.set_property(name, value);
    }
    pub fn command(&self, name: &str, args: &[&str]) {
        let result = self.mpv.command(name, args);
        if std::env::var_os("OMNIPLAYER_DEBUG").is_some() {
            eprintln!("omniplayer debug: command {name} {args:?} -> {result:?}");
        }
    }

    /// Create the render context early (called from app creation, while
    /// eframe has the GL context current). mpv's VO init fails if playback
    /// starts before a render context exists, so this must not be lazy.
    pub fn init_render(&mut self) {
        self.ensure_render_context();
        if std::env::var_os("OMNIPLAYER_DEBUG").is_some() {
            eprintln!(
                "omniplayer debug: render context ready={} error={:?}",
                self.render.is_some(),
                self.render_error
            );
        }
    }

    fn ensure_render_context(&mut self) {
        if self.render.is_some() || self.render_error.is_some() {
            return;
        }
        // Leaked on purpose: mpv keeps the ctx pointer for the lifetime of
        // the render context, and libmpv2 drops its copy of the init params.
        let loader: &'static ProcLoader = Box::leak(Box::new(ProcLoader::new()));
        match self.mpv.create_render_context([
            RenderParam::ApiType(RenderParamApiType::OpenGl),
            RenderParam::InitParams(OpenGLInitParams {
                get_proc_address: mpv_get_proc_address,
                ctx: loader,
            }),
        ]) {
            Ok(mut ctx) => {
                if let Some(egui_ctx) = self.repaint_ctx.clone() {
                    ctx.set_update_callback(move || egui_ctx.request_repaint());
                }
                // SAFETY: the render context borrows `self.mpv`, which lives
                // in the same struct and is dropped after `render` (see Drop).
                let ctx: RenderContext<'static> = unsafe { std::mem::transmute(ctx) };
                self.render = Some(ctx);
            }
            Err(e) => {
                eprintln!("omniplayer: mpv render context failed: {e:?}");
                self.render_error = Some(format!("mpv render context failed: {e:?}"));
            }
        }
    }

    fn ensure_surface(&mut self, gl: &glow::Context, width: i32, height: i32) -> bool {
        if let Some(s) = &self.surface {
            if s.width == width && s.height == height {
                return true;
            }
        }
        if std::env::var_os("OMNIPLAYER_DEBUG").is_some() {
            eprintln!("omniplayer debug: surface (re)create {width}x{height}");
        }
        unsafe {
            if let Some(old) = self.surface.take() {
                gl.delete_framebuffer(old.fbo);
                gl.delete_texture(old.texture);
                gl.delete_renderbuffer(old.depth_stencil);
                gl.delete_program(old.program);
                gl.delete_vertex_array(old.vao);
                gl.delete_buffer(old.vbo);
            }
            let texture = match gl.create_texture() {
                Ok(t) => t,
                Err(_) => return false,
            };
            gl.bind_texture(glow::TEXTURE_2D, Some(texture));
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_MIN_FILTER,
                glow::LINEAR as i32,
            );
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_MAG_FILTER,
                glow::LINEAR as i32,
            );
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_WRAP_S,
                glow::CLAMP_TO_EDGE as i32,
            );
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_WRAP_T,
                glow::CLAMP_TO_EDGE as i32,
            );
            gl.tex_image_2d(
                glow::TEXTURE_2D,
                0,
                glow::RGBA8 as i32,
                width,
                height,
                0,
                glow::RGBA,
                glow::UNSIGNED_BYTE,
                glow::PixelUnpackData::Slice(None),
            );
            let fbo = match gl.create_framebuffer() {
                Ok(f) => f,
                Err(_) => return false,
            };
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(fbo));
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::COLOR_ATTACHMENT0,
                glow::TEXTURE_2D,
                Some(texture),
                0,
            );
            // mpv's renderer may use depth/stencil; give the FBO both.
            let depth_stencil = match gl.create_renderbuffer() {
                Ok(r) => r,
                Err(_) => return false,
            };
            gl.bind_renderbuffer(glow::RENDERBUFFER, Some(depth_stencil));
            gl.renderbuffer_storage(glow::RENDERBUFFER, glow::DEPTH24_STENCIL8, width, height);
            gl.framebuffer_renderbuffer(
                glow::FRAMEBUFFER,
                glow::DEPTH_STENCIL_ATTACHMENT,
                glow::RENDERBUFFER,
                Some(depth_stencil),
            );
            gl.bind_renderbuffer(glow::RENDERBUFFER, None);
            gl.bind_framebuffer(glow::FRAMEBUFFER, None);
            gl.bind_texture(glow::TEXTURE_2D, None);

            let program = match build_program(gl) {
                Some(p) => p,
                None => return false,
            };
            let vao = match gl.create_vertex_array() {
                Ok(v) => v,
                Err(_) => return false,
            };
            let vbo = match gl.create_buffer() {
                Ok(b) => b,
                Err(_) => return false,
            };
            // Fullscreen triangle strip: pos.xy, uv.xy (uv origin bottom-left;
            // mpv renders with flip_y=true so the texture is upright here).
            #[rustfmt::skip]
            let verts: [f32; 16] = [
                -1.0, -1.0, 0.0, 0.0,
                 1.0, -1.0, 1.0, 0.0,
                -1.0,  1.0, 0.0, 1.0,
                 1.0,  1.0, 1.0, 1.0,
            ];
            gl.bind_vertex_array(Some(vao));
            gl.bind_buffer(glow::ARRAY_BUFFER, Some(vbo));
            gl.buffer_data_u8_slice(glow::ARRAY_BUFFER, bytemuck_cast(&verts), glow::STATIC_DRAW);
            gl.enable_vertex_attrib_array(0);
            gl.vertex_attrib_pointer_f32(0, 2, glow::FLOAT, false, 16, 0);
            gl.enable_vertex_attrib_array(1);
            gl.vertex_attrib_pointer_f32(1, 2, glow::FLOAT, false, 16, 8);
            gl.bind_vertex_array(None);
            gl.bind_buffer(glow::ARRAY_BUFFER, None);

            self.surface = Some(GlSurface {
                fbo,
                texture,
                depth_stencil,
                program,
                vao,
                vbo,
                width,
                height,
                has_frame: false,
            });
            true
        }
    }

    /// Called from the egui paint callback with the GL context current.
    pub fn paint(&mut self, info: egui::PaintCallbackInfo, painter: &egui_glow::Painter) {
        let gl = painter.gl();
        let vp = info.viewport_in_pixels();
        let (width, height) = (vp.width_px.max(1), vp.height_px.max(1));
        self.ensure_render_context();
        if self.render.is_none() || !self.ensure_surface(gl, width, height) {
            return;
        }
        let surface = self.surface.as_ref().unwrap();
        let fbo_id = surface.fbo.0.get() as i32;
        let needs_frame = !surface.has_frame;
        // Only clear + render when mpv signals a new frame (or the surface
        // is fresh). Clearing every paint and letting mpv skip the redraw
        // leaves black video with only subtitles/OSD visible.
        // Render every paint: mpv redraws the current frame when no new
        // one is available. (update() is only required with advanced
        // control, which we do not enable.)
        let render_now = true;
        let _ = needs_frame;
        if render_now {
            unsafe {
                // egui leaves scissor/blend state from its own primitives;
                // it must not clip or blend mpv's FBO rendering.
                gl.disable(glow::SCISSOR_TEST);
                gl.disable(glow::BLEND);
                gl.disable(glow::DEPTH_TEST);
                gl.disable(glow::STENCIL_TEST);
                gl.color_mask(true, true, true, true);
                // mpv expects near-default GL state; egui leaves its own
                // program/VAO/texture bindings behind. Reset them or mpv
                // intermittently renders black/squashed video.
                gl.use_program(None);
                gl.bind_vertex_array(None);
                gl.bind_buffer(glow::ARRAY_BUFFER, None);
                gl.bind_buffer(glow::ELEMENT_ARRAY_BUFFER, None);
                gl.active_texture(glow::TEXTURE0);
                gl.bind_texture(glow::TEXTURE_2D, None);
                gl.pixel_store_i32(glow::UNPACK_ALIGNMENT, 4);
                gl.pixel_store_i32(glow::PACK_ALIGNMENT, 4);
                gl.disable(glow::CULL_FACE);
                gl.depth_func(glow::LESS);
                gl.bind_framebuffer(glow::FRAMEBUFFER, Some(surface.fbo));
                gl.viewport(0, 0, width, height);
                gl.clear_color(0.0, 0.0, 0.0, 1.0);
                gl.clear(glow::COLOR_BUFFER_BIT);
            }
            if let Some(render) = &self.render {
                let result = render.render_with_format::<&'static ProcLoader>(
                    fbo_id,
                    width,
                    height,
                    true,
                    glow::RGBA8 as i32,
                );
                if std::env::var_os("OMNIPLAYER_DEBUG").is_some() {
                    static ONCE: std::sync::Once = std::sync::Once::new();
                    ONCE.call_once(|| {
                        eprintln!(
                            "omniplayer debug: paint fbo={fbo_id} {width}x{height} render={result:?} gl_error={}",
                            unsafe { gl.get_error() }
                        );
                    });
                }
                match result {
                    Ok(()) => {
                        if let Some(surface) = &mut self.surface {
                            surface.has_frame = true;
                        }
                    }
                    Err(e) => {
                        self.render_error = Some(format!("mpv render failed: {e:?}"));
                    }
                }
            }
        }
        let surface = self.surface.as_ref().unwrap();
        unsafe {
            gl.bind_framebuffer(glow::FRAMEBUFFER, None);
            gl.viewport(vp.left_px, vp.from_bottom_px, width, height);
            gl.disable(glow::DEPTH_TEST);
            gl.disable(glow::BLEND);
            gl.use_program(Some(surface.program));
            gl.active_texture(glow::TEXTURE0);
            gl.bind_texture(glow::TEXTURE_2D, Some(surface.texture));
            if let Some(loc) = gl.get_uniform_location(surface.program, "u_tex") {
                gl.uniform_1_i32(Some(&loc), 0);
            }
            gl.bind_vertex_array(Some(surface.vao));
            gl.draw_arrays(glow::TRIANGLE_STRIP, 0, 4);
            gl.bind_vertex_array(None);
            gl.bind_texture(glow::TEXTURE_2D, None);
            gl.use_program(None);
            gl.enable(glow::BLEND);
        }
    }
}

fn bytemuck_cast(data: &[f32]) -> &[u8] {
    unsafe { std::slice::from_raw_parts(data.as_ptr() as *const u8, data.len() * 4) }
}

unsafe fn build_program(gl: &glow::Context) -> Option<glow::Program> {
    let program = gl.create_program().ok()?;
    let mut shaders = Vec::new();
    for (kind, src) in [
        (glow::VERTEX_SHADER, QUAD_VS),
        (glow::FRAGMENT_SHADER, QUAD_FS),
    ] {
        let shader = gl.create_shader(kind).ok()?;
        gl.shader_source(shader, src);
        gl.compile_shader(shader);
        if !gl.get_shader_compile_status(shader) {
            eprintln!(
                "omniplayer: shader error: {}",
                gl.get_shader_info_log(shader)
            );
            return None;
        }
        gl.attach_shader(program, shader);
        shaders.push(shader);
    }
    gl.link_program(program);
    if !gl.get_program_link_status(program) {
        eprintln!(
            "omniplayer: program link error: {}",
            gl.get_program_info_log(program)
        );
        return None;
    }
    for shader in shaders {
        gl.detach_shader(program, shader);
        gl.delete_shader(shader);
    }
    Some(program)
}

/// Shared handle used by both the UI thread and the paint callback.
pub type SharedEngine = Arc<Mutex<Engine>>;

pub fn paint_callback(engine: SharedEngine, rect: egui::Rect) -> egui::PaintCallback {
    let callback = egui_glow::CallbackFn::new(move |info, painter| {
        if let Ok(mut engine) = engine.lock() {
            engine.paint(info, painter);
        }
    });
    egui::PaintCallback {
        rect,
        callback: Arc::new(callback),
    }
}

/// One entry from mpv's `track-list` property.
#[derive(Debug, Clone, Default)]
pub struct Track {
    pub id: i64,
    pub kind: String, // "video" | "audio" | "sub"
    pub selected: bool,
    pub lang: String,
    pub title: String,
    pub codec: String,
}

pub fn parse_tracks(json: &str) -> Vec<Track> {
    let Ok(value) = serde_json::from_str::<serde_json::Value>(json) else {
        return Vec::new();
    };
    let Some(array) = value.as_array() else {
        return Vec::new();
    };
    array
        .iter()
        .map(|t| Track {
            id: t.get("id").and_then(|v| v.as_i64()).unwrap_or(0),
            kind: t
                .get("type")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
            selected: t.get("selected").and_then(|v| v.as_bool()).unwrap_or(false),
            lang: t
                .get("lang")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
            title: t
                .get("title")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
            codec: t
                .get("codec")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string(),
        })
        .collect()
}

impl Track {
    pub fn label(&self) -> String {
        let mut parts = vec![format!("#{}", self.id)];
        if !self.lang.is_empty() {
            parts.push(self.lang.clone());
        }
        if !self.title.is_empty() {
            parts.push(self.title.clone());
        }
        if !self.codec.is_empty() {
            parts.push(format!("({})", self.codec));
        }
        parts.join(" ")
    }
}

/// One entry from mpv's `chapter-list` property.
#[derive(Debug, Clone, Default)]
pub struct Chapter {
    pub title: String,
    pub time: f64,
}

pub fn parse_chapters(json: &str) -> Vec<Chapter> {
    let Ok(value) = serde_json::from_str::<serde_json::Value>(json) else {
        return Vec::new();
    };
    let Some(array) = value.as_array() else {
        return Vec::new();
    };
    array
        .iter()
        .enumerate()
        .map(|(i, c)| Chapter {
            title: c
                .get("title")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .unwrap_or_else(|| format!("Chapter {}", i + 1)),
            time: c.get("time").and_then(|v| v.as_f64()).unwrap_or(0.0),
        })
        .collect()
}
