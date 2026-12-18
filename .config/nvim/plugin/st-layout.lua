-- Only this build of st understands private mode 7711.
if vim.env.ST_XKB_MODE ~= '7711' or vim.env.TMUX or vim.env.STY or not vim.api.nvim_ui_send then
  return
end

-- Let Escape restore command input before a fast follow-up motion.
if vim.o.ttimeoutlen > 10 then
  vim.o.ttimeoutlen = 10
end

local api = vim.api
local group = api.nvim_create_augroup('StKeyboardLayout', { clear = true })

local function use_layout(active)
  api.nvim_ui_send(active and '\27[?7711h' or '\27[?7711l')
end

local function sync_layout()
  local mode = vim.fn.mode()
  local cmd = mode == 'c' and vim.fn.getcmdtype() or ''
  use_layout(mode == 'i' or mode == 'R' or cmd == '/' or cmd == '?')
end

api.nvim_create_autocmd({ 'ModeChanged', 'VimResume', 'VimEnter' }, {
  group = group,
  callback = sync_layout,
})

api.nvim_create_autocmd({ 'VimSuspend', 'VimLeavePre' }, {
  group = group,
  callback = function() use_layout(false) end,
})
