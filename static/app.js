const state = {
  page: 1,
  limit: 12,
  total: 0,
  totalPages: 1,
  selected: new Set(),
  current: null,
  pendingAction: null,
  pendingTarget: null,
  pendingAlbum: null,
  albumAction: null,
  pendingFolder: null,
  albums: [],
  albumDetailId: null,
  folderFilter: '',
  folderAction: null,
  folderSource: null,
  folderTargets: [],
  loadedPhotos: [],
  previewDeleteNextId: null,
  photoRequestId: 0,
};

const $ = (selector) => document.querySelector(selector);
const grid = $('#photo-grid');
const searchInput = $('#search-input');
const statusFilter = $('#status-filter');
const albumStatusFilter = $('#album-status-filter');
const albumFilter = $('#album-filter');
const addToAlbumButton = $('#add-to-album-button');
const moveControls = $('.move-controls');
const removeAlbumButton = $('#remove-album-button');
const deleteButton = $('#delete-button');
const albumList = $('#album-list');
const albumPickerList = $('#album-picker-list');
const albumPickerDialog = $('#album-picker-dialog');
const albumPickerConfirm = $('#album-picker-confirm');
const newAlbumFromPicker = $('#new-album-from-picker');
const createAlbumButton = $('#create-album-button');
const undoAlbumButton = $('#undo-album-button');
const folderList = $('#folder-list');
const selectionStatus = $('#selection-status');
const selectPageButton = $('#select-page');
const folderStatus = $('#folder-status');
const folderBreadcrumb = $('#folder-breadcrumb');
const previousPageButton = $('#previous-page');
const nextPageButton = $('#next-page');
const pageSize = $('#page-size');
const pageStatus = $('#page-status');
const photoLoading = $('#photo-loading');
const photoEmpty = $('#photo-empty');
const previewDialog = $('#preview-dialog');
const confirmDialog = $('#confirm-dialog');
const folderDialog = $('#folder-dialog');
const albumDialog = $('#album-dialog');
const albumDetailView = $('#album-detail-view');
const albumDetailCover = $('#album-detail-cover');
const albumDetailTitle = $('#album-detail-title');
const albumDetailCount = $('#album-detail-count');
const albumDetailAdd = $('#album-detail-add');
const albumDetailRename = $('#album-detail-rename');
const albumDetailDelete = $('#album-detail-delete');
const albumDetailBack = $('#album-detail-back');
const albumDetailRemove = $('#album-detail-remove');
const rotateLeftButton = $('#rotate-left');
const rotateRightButton = $('#rotate-right');
const previousPhotoButton = $('#previous-photo');
const nextPhotoButton = $('#next-photo');
const previewDeleteButton = $('#preview-delete');
const previewAlbumCoverButton = $('#preview-album-cover');

function formatBytes(bytes) {
  if (!bytes) return '—';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) { value /= 1024; index += 1; }
  return `${value.toFixed(index ? 1 : 0)} ${units[index]}`;
}

function updateSelection() {
  const count = state.selected.size;
  selectionStatus.textContent = count ? `${count} foto(s) selecionada(s).` : 'Nenhuma foto selecionada.';
  addToAlbumButton.disabled = count === 0;
  moveControls.classList.toggle('has-selection', count > 0);
  removeAlbumButton.disabled = count === 0 || !albumFilter.value;
  albumDetailRemove.disabled = count === 0 || !state.albumDetailId;
  deleteButton.disabled = count === 0;
  const visibleIds = [...document.querySelectorAll('.photo-card')].map((card) => Number(card.dataset.id));
  const allVisibleSelected = visibleIds.length > 0 && visibleIds.every((id) => state.selected.has(id));
  selectPageButton.textContent = allVisibleSelected ? 'Desmarcar página' : 'Selecionar página';
  document.querySelectorAll('.photo-card').forEach((card) => {
    const selected = state.selected.has(Number(card.dataset.id));
    card.classList.toggle('selected', selected);
    card.querySelector('input').checked = selected;
  });
  if (albumPickerDialog?.open) updateAlbumPickerSelection();
}

function togglePageSelection() {
  const visibleIds = [...document.querySelectorAll('.photo-card')].map((card) => Number(card.dataset.id));
  const allVisibleSelected = visibleIds.length > 0 && visibleIds.every((id) => state.selected.has(id));
  visibleIds.forEach((id) => {
    if (allVisibleSelected) state.selected.delete(id); else state.selected.add(id);
  });
  updateSelection();
}


function photoAlbumLabel(photo) {
  if (!photo.albums?.length) return 'Sem álbum';
  const visible = photo.albums.slice(0, 2).map((album) => album.title).join(' · ');
  const extra = photo.albums.length > 2 ? ` +${photo.albums.length - 2}` : '';
  return `Álbuns: ${visible}${extra}`;
}

function cardFor(photo) {
  const item = document.createElement('li');
  const card = document.createElement('article');
  const previewButton = document.createElement('button');
  card.className = 'photo-card';
  card.dataset.id = photo.id;
  card.draggable = true;
  previewButton.type = 'button';
  previewButton.className = 'photo-preview';
  previewButton.innerHTML = `
    <figure>
      <img src="${photo.thumbnail}" alt="${escapeHtml(photo.filename)}" width="420" height="320" loading="lazy">
      <figcaption>
        <strong>${escapeHtml(photo.filename)}</strong>
        <small>${escapeHtml(photo.capture_date || 'Sem data')} · ${photo.gps ? 'GPS' : 'sem GPS'}</small>
        <small class="photo-albums">${escapeHtml(photoAlbumLabel(photo))}</small>
      </figcaption>
    </figure>`;
  const checkbox = document.createElement('input');
  checkbox.className = 'card-check';
  checkbox.type = 'checkbox';
  checkbox.setAttribute('aria-label', `Selecionar ${photo.filename}`);
  checkbox.addEventListener('change', () => toggleSelection(photo.id));
  previewButton.addEventListener('click', () => openPreview(photo));
  card.addEventListener('dragstart', (event) => {
    if (!state.selected.has(photo.id)) {
      state.selected.clear();
      state.selected.add(photo.id);
      updateSelection();
    }
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('text/plain', String(photo.id));
  });
  card.addEventListener('dragover', (event) => {
    if (!albumFilter.value) return;
    event.preventDefault();
    card.classList.add('reorder-target');
  });
  card.addEventListener('dragleave', () => card.classList.remove('reorder-target'));
  card.addEventListener('drop', (event) => {
    if (!albumFilter.value) return;
    event.preventDefault();
    card.classList.remove('reorder-target');
    const draggedId = Number(event.dataTransfer.getData('text/plain'));
    if (draggedId && draggedId !== photo.id) reorderAlbum(draggedId, photo.id).catch(reportError);
  });
  card.append(checkbox, previewButton);
  item.append(card);
  return item;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>'"]/g, (character) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[character]));
}

function toggleSelection(id) {
  if (state.selected.has(id)) state.selected.delete(id); else state.selected.add(id);
  updateSelection();
}

function setPhotosLoading(loading) {
  photoLoading.hidden = !loading;
  previousPageButton.disabled = loading || state.page <= 1;
  nextPageButton.disabled = loading || state.page >= state.totalPages || state.total === 0;
  selectPageButton.disabled = loading;
  grid.setAttribute('aria-busy', String(loading));
}

async function loadPhotos(reset = false) {
  const requestId = ++state.photoRequestId;
  if (reset) state.page = 1;
  state.selected.clear();
  updateSelection();
  setPhotosLoading(true);
  const params = new URLSearchParams({
    offset: String((state.page - 1) * state.limit),
    limit: String(state.limit),
    q: searchInput.value,
    status: statusFilter.value,
    album_status: albumStatusFilter.value,
    album: albumFilter.value,
    folder: state.folderFilter,
  });
  try {
    const response = await fetch(`/api/photos?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Não foi possível carregar as fotos.');
    if (requestId !== state.photoRequestId) return;
    state.total = data.total;
    state.totalPages = Math.max(1, Math.ceil(state.total / state.limit));
    if (state.total > 0 && state.page > state.totalPages) {
      state.page = state.totalPages;
      return loadPhotos();
    }
    state.loadedPhotos = [];
    grid.replaceChildren();
    data.items.forEach((photo) => {
      state.loadedPhotos.push(photo);
      grid.append(cardFor(photo));
    });
    photoEmpty.hidden = data.items.length > 0;
    updatePagination();
    updateSelection();
  } finally {
    if (requestId === state.photoRequestId) setPhotosLoading(false);
  }
}

function updatePagination() {
  previousPageButton.disabled = state.page <= 1;
  nextPageButton.disabled = state.page >= state.totalPages || state.total === 0;
  pageStatus.textContent = state.total
    ? `Página ${state.page} de ${state.totalPages} · ${state.total.toLocaleString('pt-BR')} fotos`
    : 'Nenhuma foto encontrada';
}

function changePage(direction) {
  const page = state.page + direction;
  if (page < 1 || page > state.totalPages) return;
  state.page = page;
  loadPhotos().catch(reportError);
}

function updateAlbumDetail() {
  const album = state.albums.find((item) => item.id === state.albumDetailId);
  if (!album) return;
  albumDetailTitle.textContent = album.title;
  albumDetailCount.textContent = `${album.count.toLocaleString('pt-BR')} foto(s)`;
  albumDetailCover.hidden = !album.cover_thumbnail;
  albumDetailCover.src = album.cover_thumbnail || '';
  albumDetailCover.alt = album.cover_thumbnail ? `Capa do álbum ${album.title}` : '';
  albumDetailRemove.disabled = state.selected.size === 0;
}

function openAlbumDetail(albumId) {
  state.albumDetailId = Number(albumId);
  albumFilter.value = String(state.albumDetailId);
  document.body.classList.add('album-detail-mode');
  albumDetailView.hidden = false;
  updateAlbumDetail();
  loadPhotos(true).catch(reportError);
}

function closeAlbumDetail() {
  state.albumDetailId = null;
  state.pendingAlbum = null;
  document.body.classList.remove('album-detail-mode');
  albumDetailView.hidden = true;
  albumFilter.value = '';
  loadPhotos(true).catch(reportError);
}

function selectPhotosForAlbum() {
  const albumId = state.albumDetailId;
  closeAlbumDetail();
  state.pendingAlbum = albumId;
  updateSelection();
  selectionStatus.textContent = 'Selecione as fotos para adicionar ao álbum.';
}

async function loadAlbums() {
  const response = await fetch('/api/albums');
  const albums = await response.json();
  if (!response.ok) throw new Error(albums.error || 'Não foi possível carregar os álbuns.');
  const selectedAlbum = albumFilter.value;
  state.albums = albums;
  albumFilter.replaceChildren(new Option('Todos os álbuns', ''));
  albumPickerList.replaceChildren();
  albumList.replaceChildren();
  albums.forEach((album) => {
    const label = `${album.title} (${album.count})`;
    albumFilter.append(new Option(label, String(album.id)));
    const pickerItem = document.createElement('li');
    const pickerButton = document.createElement('button');
    pickerButton.type = 'button';
    pickerButton.className = 'album-picker-option';
    pickerButton.dataset.albumId = album.id;
    pickerButton.innerHTML = `${album.cover_thumbnail ? `<img src="${album.cover_thumbnail}" alt="">` : '<span class="album-cover-placeholder" aria-hidden="true">▧</span>'}<span><strong>${escapeHtml(album.title)}</strong><small>${album.count} foto(s)</small></span>`;
    pickerButton.addEventListener('click', () => {
      state.pendingAlbum = album.id;
      updateAlbumPickerSelection();
    });
    pickerItem.append(pickerButton);
    albumPickerList.append(pickerItem);
    const item = document.createElement('li');
    item.className = 'album-list-item';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'album-card';
    button.dataset.albumId = album.id;
    button.innerHTML = `${album.cover_thumbnail ? `<img src="${album.cover_thumbnail}" alt="">` : '<span class="album-cover-placeholder" aria-hidden="true">▧</span>'}<span><strong>${escapeHtml(album.title)}</strong><small>${album.count} foto(s)</small></span>`;
    button.addEventListener('click', () => openAlbumDetail(album.id));
    const actions = document.createElement('div');
    actions.className = 'album-actions';
    const rename = folderAction('Renomear', () => openRenameAlbum(album));
    const remove = folderAction('Excluir', () => askDeleteAlbum(album));
    actions.append(rename, remove);
    item.append(button, actions);
    albumList.append(item);
  });
  if (selectedAlbum && albums.some((album) => String(album.id) === selectedAlbum)) albumFilter.value = selectedAlbum;
  if (state.albumDetailId) updateAlbumDetail();
  updateAlbumPickerSelection();
  removeAlbumButton.disabled = state.selected.size === 0 || !albumFilter.value;
  deleteButton.disabled = state.selected.size === 0;
}

function updateAlbumPickerSelection() {
  document.querySelectorAll('.album-picker-option').forEach((button) => {
    button.classList.toggle('selected', Number(button.dataset.albumId) === state.pendingAlbum);
  });
  const selectedPhotos = [...state.selected].map((id) => state.loadedPhotos.find((photo) => photo.id === id)).filter(Boolean);
  const alreadyInAlbum = selectedPhotos.length === state.selected.size && selectedPhotos.length > 0 && selectedPhotos.every((photo) => photo.albums?.some((album) => album.id === state.pendingAlbum));
  albumPickerConfirm.disabled = !state.pendingAlbum || state.selected.size === 0 || alreadyInAlbum;
  albumPickerConfirm.textContent = alreadyInAlbum ? 'Já está no álbum' : 'Adicionar fotos';
}

async function loadFolders() {
  const response = await fetch('/api/folders');
  const tree = await response.json();
  folderList.replaceChildren();
  state.folderTargets = [];
  collectFolderTargets(tree.children);
  renderFolderTree(tree.children, folderList);
}

function collectFolderTargets(nodes) {
  nodes.forEach((folder) => {
    state.folderTargets.push(folder);
    collectFolderTargets(folder.children);
  });
}

function renderFolderTree(nodes, parent) {
  nodes.forEach((folder) => {
    const item = document.createElement('li');
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = `${folder.name} (${folder.count.toLocaleString('pt-BR')})`;
    details.append(summary);
    const target = document.createElement('button');
    target.type = 'button';
    target.className = 'folder-drop';
    target.dataset.target = folder.target;
    target.textContent = 'Arrastar para esta pasta';
    attachDropTarget(target, folder.target, folder.name);
    details.append(target);
    const protectedFolder = folder.target === '_Duplicados' || folder.target.startsWith('_Duplicados/') || folder.target.startsWith('organizador-fotos/');
    if (!protectedFolder) {
      const actions = document.createElement('div');
      actions.className = 'folder-actions';
      actions.append(folderAction('Filtrar', () => setFolderFilter(folder.target, folder.name)));
      actions.append(folderAction('Nova subpasta', () => openCreateFolder(folder.target)));
      actions.append(folderAction('Renomear', () => openRenameFolder(folder)));
      actions.append(folderAction('Mover', () => openMoveFolder(folder)));
      actions.append(folderAction('Excluir', () => askDeleteFolder(folder)));
      details.append(actions);
    }
    if (folder.children.length) {
      const children = document.createElement('ul');
      children.className = 'folder-tree-children';
      children.hidden = true;
      details.addEventListener('toggle', () => {
        if (details.open && !children.dataset.rendered) {
          renderFolderTree(folder.children, children);
          children.dataset.rendered = 'true';
        }
        children.hidden = !details.open;
      });
      details.append(children);
    }
    item.append(details);
    parent.append(item);
  });
}

function folderAction(label, action) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'folder-action';
  button.textContent = label;
  button.addEventListener('click', (event) => {
    event.stopPropagation();
    action();
  });
  return button;
}

function openCreateFolder(parent) {
  state.folderAction = 'create';
  state.folderSource = null;
  $('#folder-dialog-title').textContent = 'Criar pasta';
  $('#folder-name-input').value = '';
  $('#folder-name-input').disabled = false;
  $('#folder-parent-label').hidden = false;
  populateFolderParents(parent);
  folderDialog.showModal();
}

function openRenameFolder(folder) {
  state.folderAction = 'rename';
  state.folderSource = folder.target;
  $('#folder-dialog-title').textContent = `Renomear ${folder.name}`;
  $('#folder-name-input').value = folder.name;
  $('#folder-name-input').disabled = false;
  $('#folder-parent-label').hidden = true;
  $('#folder-parent-select').hidden = true;
  folderDialog.showModal();
}

function openMoveFolder(folder) {
  state.folderAction = 'move';
  state.folderSource = folder.target;
  $('#folder-dialog-title').textContent = `Mover ${folder.name}`;
  $('#folder-name-input').value = folder.name;
  $('#folder-name-input').disabled = true;
  $('#folder-parent-label').hidden = false;
  $('#folder-parent-select').hidden = false;
  populateFolderParents(folder.target);
  folderDialog.showModal();
}

function populateFolderParents(source = '') {
  const select = $('#folder-parent-select');
  select.replaceChildren();
  state.folderTargets
    .filter((folder) => folder.target !== source && !folder.target.startsWith(`${source}/`) && !folder.target.startsWith('_Duplicados'))
    .forEach((folder) => select.append(new Option(folder.target, folder.target)));
  if (!select.options.length) select.append(new Option('02-Albuns-tematicos', '02-Albuns-tematicos'));
}

function askDeleteFolder(folder) {
  state.pendingAction = 'folder-delete';
  state.pendingFolder = folder.target;
  $('#confirm-title').textContent = 'Confirmar exclusão da pasta';
  $('#confirm-message').textContent = `Mover a pasta “${folder.name}” e todo o seu conteúdo para a lixeira?`;
  $('#confirm-move').textContent = 'Excluir pasta';
  confirmDialog.showModal();
}

async function submitFolderAction() {
  const name = $('#folder-name-input').value.trim();
  const parent = $('#folder-parent-select').value;
  const payloads = {
    create: ['/api/folder/create', { parent, name }],
    rename: ['/api/folder/rename', { source: state.folderSource, name }],
    move: ['/api/folder/move', { source: state.folderSource, parent }],
  };
  const [url, payload] = payloads[state.folderAction];
  const response = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível alterar a pasta.');
  folderDialog.close();
  await Promise.all([loadAlbums(), loadFolders(), loadPhotos(true)]);
  selectionStatus.textContent = 'Pasta atualizada.';
}

function updateFolderBreadcrumb() {
  folderBreadcrumb.replaceChildren();
  if (!state.folderFilter) {
    folderBreadcrumb.hidden = true;
    return;
  }
  const list = document.createElement('ol');
  const parts = state.folderFilter.split('/');
  const crumbs = [{ label: 'Pictures', target: '' }];
  parts.forEach((part, index) => crumbs.push({ label: part, target: parts.slice(0, index + 1).join('/') }));
  crumbs.forEach((crumb, index) => {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = crumb.label;
    button.setAttribute('aria-current', index === crumbs.length - 1 ? 'location' : 'false');
    button.addEventListener('click', () => setFolderFilter(crumb.target, crumb.label));
    item.append(button);
    list.append(item);
  });
  folderBreadcrumb.append(list);
  folderBreadcrumb.hidden = false;
}

function setFolderFilter(folder, label) {
  state.folderFilter = folder;
  folderStatus.textContent = folder ? label : 'Todas as pastas';
  updateFolderBreadcrumb();
  loadPhotos(true).catch(reportError);
}

function attachDropTarget(target, folder, label) {
  target.addEventListener('click', () => setFolderFilter(folder, label));
  target.addEventListener('dragover', (event) => {
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    target.classList.add('drag-over');
  });
  target.addEventListener('dragleave', () => target.classList.remove('drag-over'));
  target.addEventListener('drop', (event) => {
    event.preventDefault();
    target.classList.remove('drag-over');
    const draggedId = Number(event.dataTransfer.getData('text/plain'));
    if (draggedId && !state.selected.has(draggedId)) {
      state.selected.clear();
      state.selected.add(draggedId);
      updateSelection();
    }
    askMoveTo(folder, label);
  });
}

async function loadStats() {
  const response = await fetch('/api/stats');
  const stats = await response.json();
  $('#stat-total').textContent = stats.total.toLocaleString('pt-BR');
  $('#stat-dated').textContent = stats.dated.toLocaleString('pt-BR');
  $('#stat-gps').textContent = stats.gps.toLocaleString('pt-BR');
}

function openPreview(photo) {
  state.current = photo;
  $('#preview-title').textContent = photo.filename;
  const image = $('#preview-image');
  image.src = `/media/${photo.id}?v=${photo.version}`;
  image.alt = photo.filename;
  $('#preview-details').textContent = `${photo.path} · ${photo.capture_date || 'Sem data'} · ${photo.gps ? 'GPS disponível' : 'sem GPS'} · ${formatBytes(photo.size)}`;
  previewAlbumCoverButton.hidden = !albumFilter.value;
  updatePreviewNavigation();
  previewDialog.showModal();
}

function updatePreviewNavigation() {
  const index = state.loadedPhotos.findIndex((photo) => photo.id === state.current?.id);
  previousPhotoButton.disabled = index <= 0;
  nextPhotoButton.disabled = index < 0 || index >= state.loadedPhotos.length - 1;
}

async function reorderAlbum(photoId, beforeId) {
  const response = await fetch(`/api/albums/${albumFilter.value}/photos/order`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_id: photoId, before_id: beforeId }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível reordenar o álbum.');
  await Promise.all([loadAlbums(), loadPhotos()]);
  selectionStatus.textContent = 'Ordem do álbum atualizada.';
}

function navigatePreview(direction) {
  const index = state.loadedPhotos.findIndex((photo) => photo.id === state.current?.id);
  const next = state.loadedPhotos[index + direction];
  if (next) openPreview(next);
}

function askDeleteCurrent() {
  if (!state.current) return;
  const index = state.loadedPhotos.findIndex((photo) => photo.id === state.current.id);
  state.previewDeleteNextId = state.loadedPhotos[index + 1]?.id || null;
  state.selected.clear();
  state.selected.add(state.current.id);
  updateSelection();
  previewDialog.close();
  deleteSelected().catch(reportError);
}


async function rotateCurrent(degrees) {
  if (!state.current) return;
  rotateLeftButton.disabled = true;
  rotateRightButton.disabled = true;
  try {
    const response = await fetch('/api/rotate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: state.current.id, degrees }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Não foi possível rotacionar a foto.');
    const version = data.version || Date.now();
    state.current.version = version;
    $('#preview-image').src = `/media/${state.current.id}?v=${version}`;
    const cardImage = document.querySelector(`.photo-card[data-id="${state.current.id}"] img`);
    if (cardImage) cardImage.src = `/media/${state.current.id}?thumb=1&v=${version}`;
    selectionStatus.textContent = `Rotação de ${Math.abs(degrees)}° salva.`;
  } catch (error) {
    reportError(error);
  } finally {
    rotateLeftButton.disabled = false;
    rotateRightButton.disabled = false;
  }
}

function openCreateAlbum() {
  state.albumAction = 'create';
  state.pendingAlbum = null;
  $('#album-dialog-title').textContent = 'Criar álbum';
  $('#album-submit').textContent = 'Criar álbum';
  $('#album-name-input').value = '';
  $('#album-dialog-help').textContent = state.selected.size
    ? `${state.selected.size} foto(s) selecionada(s) serão associadas ao álbum. Os arquivos não serão movidos.`
    : 'O álbum será criado vazio. Depois você poderá adicionar fotos.';
  albumDialog.showModal();
}

function submitAlbum() {
  return state.albumAction === 'rename' ? renameAlbum() : createAlbum();
}

async function createAlbum() {
  const title = $('#album-name-input').value.trim();
  if (!title) return;
  const response = await fetch('/api/albums', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, photo_ids: [...state.selected] }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível criar o álbum.');
  albumDialog.close();
  state.selected.clear();
  await loadAlbums();
  openAlbumDetail(data.album.id);
  selectionStatus.textContent = `Álbum “${data.album.title}” criado.`;
}

function openAlbumPicker() {
  if (state.selected.size === 0) return;
  updateAlbumPickerSelection();
  albumPickerDialog.showModal();
}

async function addSelectedToAlbum() {
  const response = await fetch(`/api/albums/${state.pendingAlbum}/photos`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_ids: [...state.selected] }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível adicionar as fotos ao álbum.');
  state.selected.clear();
  state.pendingAlbum = null;
  await Promise.all([loadAlbums(), loadPhotos(true)]);
  selectionStatus.textContent = `${data.added.length} foto(s) adicionada(s) ao álbum.`;
}

async function confirmAlbumAddition() {
  if (!state.pendingAlbum) return;
  albumPickerDialog.close();
  await addSelectedToAlbum();
}

function openRenameAlbum(album) {
  state.albumAction = 'rename';
  state.pendingAlbum = album.id;
  $('#album-dialog-title').textContent = 'Renomear álbum';
  $('#album-name-input').value = album.title;
  $('#album-dialog-help').textContent = 'As fotos permanecerão associadas ao álbum.';
  $('#album-submit').textContent = 'Salvar';
  albumDialog.showModal();
}

async function renameAlbum() {
  const title = $('#album-name-input').value.trim();
  if (!title) return;
  const response = await fetch(`/api/albums/${state.pendingAlbum}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível renomear o álbum.');
  albumDialog.close();
  state.albumAction = null;
  state.pendingAlbum = null;
  await loadAlbums();
  loadPhotos(true).catch(reportError);
  selectionStatus.textContent = 'Álbum renomeado.';
}

function askDeleteAlbum(album) {
  state.pendingAction = 'album-delete';
  state.pendingAlbum = album.id;
  $('#confirm-title').textContent = 'Excluir álbum';
  $('#confirm-message').textContent = `Excluir o álbum “${album.title}”? As fotos não serão excluídas.`;
  $('#confirm-move').textContent = 'Excluir álbum';
  confirmDialog.showModal();
}

async function deleteAlbum() {
  const response = await fetch(`/api/albums/${state.pendingAlbum}`, { method: 'DELETE' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível excluir o álbum.');
  state.pendingAlbum = null;
  state.albumDetailId = null;
  document.body.classList.remove('album-detail-mode');
  albumDetailView.hidden = true;
  albumFilter.value = '';
  await Promise.all([loadAlbums(), loadPhotos(true)]);
  selectionStatus.textContent = 'Álbum excluído. As fotos foram preservadas.';
}

function askRemoveFromAlbum() {
  if (!albumFilter.value || state.selected.size === 0) return;
  state.pendingAction = 'album-remove';
  state.pendingAlbum = Number(albumFilter.value);
  $('#confirm-title').textContent = 'Remover do álbum';
  $('#confirm-message').textContent = `Remover ${state.selected.size} foto(s) do álbum? As fotos não serão excluídas.`;
  $('#confirm-move').textContent = 'Remover fotos';
  confirmDialog.showModal();
}

async function removeSelectedFromAlbum() {
  const response = await fetch(`/api/albums/${state.pendingAlbum}/photos`, {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_ids: [...state.selected] }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível remover as fotos do álbum.');
  state.selected.clear();
  state.pendingAlbum = null;
  await Promise.all([loadAlbums(), loadPhotos(true)]);
  selectionStatus.textContent = `${data.removed.length} foto(s) removida(s) do álbum.`;
}

async function setCurrentAsAlbumCover() {
  if (!albumFilter.value || !state.current) return;
  const response = await fetch(`/api/albums/${albumFilter.value}/cover`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ photo_id: state.current.id }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível alterar a capa.');
  await loadAlbums();
  selectionStatus.textContent = 'Capa do álbum atualizada.';
}

function askMoveTo(target, label) {
  if (state.selected.size === 0) return;
  state.pendingAction = 'move';
  state.pendingTarget = target;
  $('#confirm-title').textContent = 'Confirmar reclassificação';
  $('#confirm-message').textContent = `Mover ${state.selected.size} foto(s) para “${label}”?`;
  $('#confirm-move').textContent = 'Mover fotos';
  confirmDialog.showModal();
}

function askDelete() {
  if (state.selected.size === 0) return;
  state.pendingAction = 'delete';
  $('#confirm-title').textContent = 'Confirmar exclusão';
  $('#confirm-message').textContent = `Enviar ${state.selected.size} foto(s) para a lixeira? A ação poderá ser desfeita.`;
  $('#confirm-move').textContent = 'Excluir';
  confirmDialog.showModal();
}

async function moveSelected() {
  const target = state.pendingTarget;
  if (!target) return;
  const response = await fetch('/api/move', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids: [...state.selected], target }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível mover as fotos.');
  state.selected.clear();
  state.pendingTarget = null;
  await Promise.all([loadAlbums(), loadFolders(), loadStats(), loadPhotos(true)]);
  selectionStatus.textContent = `${data.moved.length} foto(s) movida(s) fisicamente.`;
}

async function deleteSelected() {
  const response = await fetch('/api/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids: [...state.selected] }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível excluir as fotos.');
  state.selected.clear();
  state.pendingTarget = null;
  const nextId = state.previewDeleteNextId;
  state.previewDeleteNextId = null;
  await Promise.all([loadFolders(), loadStats(), loadPhotos()]);
  const nextPhoto = nextId && state.loadedPhotos.find((photo) => photo.id === nextId);
  if (nextPhoto) {
    openPreview(nextPhoto);
  } else {
    selectionStatus.textContent = `${data.deleted.length} foto(s) enviadas para a lixeira.`;
  }
}

async function deleteFolderSelected() {
  const response = await fetch('/api/folder/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source: state.pendingFolder }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível excluir a pasta.');
  state.pendingFolder = null;
  await Promise.all([loadAlbums(), loadFolders(), loadStats(), loadPhotos(true)]);
  selectionStatus.textContent = 'Pasta enviada para a lixeira.';
}

async function scan() {
  const response = await fetch('/api/scan', { method: 'POST' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Falha ao atualizar o índice.');
  await Promise.all([loadAlbums(), loadFolders(), loadStats(), loadPhotos(true)]);
}

async function undo() {
  const response = await fetch('/api/undo', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível desfazer.');
  await Promise.all([loadAlbums(), loadFolders(), loadStats(), loadPhotos(true)]);
  selectionStatus.textContent = `${data.undone} foto(s) restaurada(s).`;
}

async function undoAlbum() {
  const response = await fetch('/api/albums/undo', { method: 'POST' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Não foi possível desfazer a alteração do álbum.');
  await Promise.all([loadAlbums(), loadPhotos(true)]);
  selectionStatus.textContent = 'Alteração de álbum desfeita.';
}

function reportError(error) { selectionStatus.textContent = error.message; }

searchInput.addEventListener('input', () => loadPhotos(true).catch(reportError));
statusFilter.addEventListener('change', () => loadPhotos(true).catch(reportError));
albumStatusFilter.addEventListener('change', () => loadPhotos(true).catch(reportError));
albumFilter.addEventListener('change', () => loadPhotos(true).catch(reportError));
previousPageButton.addEventListener('click', () => changePage(-1));
nextPageButton.addEventListener('click', () => changePage(1));
pageSize.addEventListener('change', () => {
  state.limit = Number(pageSize.value);
  loadPhotos(true).catch(reportError);
});
selectPageButton.addEventListener('click', togglePageSelection);
addToAlbumButton.addEventListener('click', openAlbumPicker);
removeAlbumButton.addEventListener('click', askRemoveFromAlbum);
createAlbumButton.addEventListener('click', openCreateAlbum);
albumPickerConfirm.addEventListener('click', (event) => {
  event.preventDefault();
  confirmAlbumAddition().catch(reportError);
});
newAlbumFromPicker.addEventListener('click', () => {
  albumPickerDialog.close();
  openCreateAlbum();
});
albumDetailBack.addEventListener('click', closeAlbumDetail);
albumDetailAdd.addEventListener('click', selectPhotosForAlbum);
albumDetailRemove.addEventListener('click', askRemoveFromAlbum);
albumDetailRename.addEventListener('click', () => {
  const album = state.albums.find((item) => item.id === state.albumDetailId);
  if (album) openRenameAlbum(album);
});
albumDetailDelete.addEventListener('click', () => {
  const album = state.albums.find((item) => item.id === state.albumDetailId);
  if (album) askDeleteAlbum(album);
});
$('#confirm-move').addEventListener('click', (event) => {
  event.preventDefault();
  confirmDialog.close();
  const action = state.pendingAction;
  state.pendingAction = null;
  (action === 'delete' ? deleteSelected() : action === 'folder-delete' ? deleteFolderSelected() : action === 'album-add' ? addSelectedToAlbum() : action === 'album-remove' ? removeSelectedFromAlbum() : action === 'album-delete' ? deleteAlbum() : moveSelected()).catch(reportError);
});
$('#folder-submit').addEventListener('click', (event) => {
  event.preventDefault();
  submitFolderAction().catch(reportError);
});
$('#album-submit').addEventListener('click', (event) => {
  event.preventDefault();
  submitAlbum().catch(reportError);
});
rotateLeftButton.addEventListener('click', () => rotateCurrent(90));
rotateRightButton.addEventListener('click', () => rotateCurrent(-90));
previousPhotoButton.addEventListener('click', () => navigatePreview(-1));
nextPhotoButton.addEventListener('click', () => navigatePreview(1));
previewDeleteButton.addEventListener('click', askDeleteCurrent);
previewAlbumCoverButton.addEventListener('click', () => setCurrentAsAlbumCover().catch(reportError));
$('#delete-button').addEventListener('click', askDelete);
$('#undo-button').addEventListener('click', () => undo().catch(reportError));
undoAlbumButton.addEventListener('click', () => undoAlbum().catch(reportError));
$('#scan-button').addEventListener('click', () => scan().catch(reportError));

$('#clear-folder').addEventListener('click', () => setFolderFilter('', 'Todas as pastas'));
Promise.all([loadAlbums(), loadFolders(), loadStats(), loadPhotos(true)]).catch(reportError);
