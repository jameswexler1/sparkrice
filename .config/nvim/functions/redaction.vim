" Display-only redaction for the current buffer. Toggle with ,z or :RedactToggle.
" Text, registers, files, and spelling suggestions still contain the real words.
if exists('g:loaded_redaction')
  finish
endif
let g:loaded_redaction = 1

lua << EOF
local api = vim.api
local ns = api.nvim_create_namespace('redaction')
local windows = {}
local markdown = {}
local saved_cursor

local function highlights()
  -- Do not set nocombine or underline attributes: native SpellBad/SpellCap
  -- underlines and their special colors must survive the mask.
  local mask = { fg = '#444444', bg = '#444444', ctermfg = 238, ctermbg = 238 }
  local selection = { fg = '#666666', bg = '#666666', ctermfg = 241, ctermbg = 241 }
  api.nvim_set_hl(0, 'RedactionMask', mask)
  api.nvim_set_hl(ns, 'Visual', selection)
  api.nvim_set_hl(ns, 'VisualNOS', selection)
  api.nvim_set_hl(ns, 'Folded', mask)
  api.nvim_set_hl(ns, 'Conceal', mask)
end

local function release(win)
  local state = windows[win]
  if state and api.nvim_win_is_valid(win) then
    pcall(vim.fn.matchdelete, state.match, win)
    api.nvim_win_set_hl_ns(win, state.namespace)
  end
  windows[win] = nil
end

local function sync()
  for win in pairs(windows) do
    if not api.nvim_win_is_valid(win) then
      windows[win] = nil
    end
  end
  for _, win in ipairs(api.nvim_list_wins()) do
    local buf = api.nvim_win_get_buf(win)
    local enabled = vim.b[buf].redaction_enabled == true
    local state = windows[win]
    if state and (state.buf ~= buf or not enabled) then
      release(win)
      state = nil
    end
    if enabled and not state then
      local previous = api.nvim_get_hl_ns({ winid = win })
      -- A split may inherit its parent's highlight namespace.
      if previous == ns then
        previous = -1
        for _, parent in pairs(windows) do
          if parent.buf == buf then
            previous = parent.namespace
            break
          end
        end
      end
      -- Remove only inherited copies of our own match, never other plugins'.
      for _, match in ipairs(vim.fn.getmatches(win)) do
        if match.group == 'RedactionMask' then
          vim.fn.matchdelete(match.id, win)
        end
      end
      windows[win] = {
        buf = buf,
        namespace = previous,
        match = vim.fn.matchadd('RedactionMask', [[\S]], 10000, -1, { window = win }),
      }
      api.nvim_win_set_hl_ns(win, ns)
    end
  end

  -- A terminal's block cursor can paint the underlying letter in a new color.
  -- Keep modes distinct without a block: underline for Normal/Visual/Replace,
  -- vertical bar for Insert. Restore the user's style outside masked text.
  if vim.b.redaction_enabled then
    if not saved_cursor then
      saved_cursor = vim.o.guicursor
      local shapes = 'a:hor20,i-ci-ve:ver25'
      vim.o.guicursor = saved_cursor == '' and shapes or saved_cursor .. ',' .. shapes
    end
  elseif saved_cursor then
    vim.o.guicursor = saved_cursor
    saved_cursor = nil
  end
end

local function suspend_markdown(buf)
  -- Rendered Markdown uses virtual text that a buffer match cannot cover.
  -- Only touch an already-loaded, attached renderer and remember its state.
  local state = package.loaded['render-markdown.state']
  local manager = package.loaded['render-markdown.core.manager']
  if state and manager and manager.attached(buf) then
    markdown[buf] = state.get(buf).enabled
    manager.set_buf(buf, false)
    local ui = package.loaded['render-markdown.core.ui']
    if ui then
      api.nvim_buf_clear_namespace(buf, ui.ns, 0, -1)
    end
  end
end

local function restore_markdown(buf)
  local enabled = markdown[buf]
  markdown[buf] = nil
  local manager = package.loaded['render-markdown.core.manager']
  if enabled ~= nil and manager then
    manager.set_buf(buf, enabled)
  end
end

local function toggle()
  local buf = api.nvim_get_current_buf()
  if vim.bo[buf].buftype ~= '' then
    vim.notify('Redaction is available in ordinary text buffers.', vim.log.levels.INFO)
    return
  end
  vim.b[buf].redaction_enabled = not vim.b[buf].redaction_enabled
  if vim.b[buf].redaction_enabled then
    suspend_markdown(buf)
  else
    restore_markdown(buf)
  end
  sync()
  vim.cmd.redraw()
  api.nvim_echo({ { 'Redaction ' .. (vim.b[buf].redaction_enabled and 'on' or 'off') } }, false, {})
end

highlights()
api.nvim_create_user_command('RedactToggle', toggle, { desc = 'Toggle grey text redaction' })
vim.keymap.set('n', '<leader>z', toggle, { desc = 'Toggle grey text redaction', silent = true })

local group = api.nvim_create_augroup('TextRedaction', { clear = true })
api.nvim_create_autocmd({ 'BufEnter', 'BufWinEnter', 'WinEnter', 'WinNew', 'TabEnter', 'WinClosed' }, {
  group = group,
  callback = sync,
})
api.nvim_create_autocmd('BufWipeout', {
  group = group,
  callback = function(event)
    markdown[event.buf] = nil
    for win, state in pairs(windows) do
      if state.buf == event.buf then
        release(win)
      end
    end
  end,
})
api.nvim_create_autocmd('ColorScheme', { group = group, callback = highlights })
api.nvim_create_autocmd('VimLeavePre', {
  group = group,
  callback = function()
    if saved_cursor then
      vim.o.guicursor = saved_cursor
    end
  end,
})
EOF
