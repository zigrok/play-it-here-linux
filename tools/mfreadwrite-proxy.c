#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

typedef struct reader_proxy {
    IMFSourceReaderEx iface;
    LONG refs;
    IMFSourceReaderEx *inner;
    LONG samples;
    LONG id;
    WCHAR backing_path[MAX_PATH];
} reader_proxy;

static LONG next_reader_id;
static LONG active_readers;

static reader_proxy *proxy(IMFSourceReaderEx *iface)
{
    return CONTAINING_RECORD(iface, reader_proxy, iface);
}

static BOOL game_stream_layout_matches(void)
{
    static const BYTE call_pattern[] = {
        0x53,
        0xff, 0xb7, 0x30, 0x01, 0x00, 0x00,
        0xff, 0xb7, 0x20, 0x01, 0x00, 0x00,
        0xff, 0x15, 0x64, 0x32, 0x70, 0x00
    };
    static const BYTE deallocator_pattern[] = {
        0x83, 0xc8, 0xff, 0x8b, 0x4c, 0x24, 0x08, 0x33,
        0xd2, 0xf7, 0x74, 0x24, 0x0c
    };
    BYTE *image = (BYTE *)GetModuleHandleW(NULL);
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)image;
    IMAGE_NT_HEADERS32 *headers;
    WCHAR filename[MAX_PATH];
    WCHAR *basename;
    if (!GetModuleFileNameW(NULL, filename, MAX_PATH)) return FALSE;
    basename = wcsrchr(filename, L'\\');
    if (_wcsicmp(basename ? basename + 1 : filename, L"game.exe")) return FALSE;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return FALSE;
    headers = (IMAGE_NT_HEADERS32 *)(image + dos->e_lfanew);
    return headers->Signature == IMAGE_NT_SIGNATURE &&
            headers->OptionalHeader.Magic == IMAGE_NT_OPTIONAL_HDR32_MAGIC &&
            headers->OptionalHeader.SizeOfImage >= 0x11c3c0 + sizeof(call_pattern) &&
            !memcmp(image + 0x2a80, deallocator_pattern, sizeof(deallocator_pattern)) &&
            !memcmp(image + 0x11c3c0, call_pattern, sizeof(call_pattern));
}

/*
 * The supported game build keeps the movie vector, IStream, and IMFByteStream
 * after reader creation. The spooled reader is independent, so these large
 * low-address allocations can be released immediately.
 */
static BOOL release_game_stream_storage(IMFByteStream *stream, IMFSourceReader **reader)
{
    BYTE *image = (BYTE *)GetModuleHandleW(NULL);
    BYTE *owner;
    BYTE **begin, **end, **capacity;
    IMFByteStream **owned_stream;
    IStream **owned_storage;
    BYTE *allocation;
    IMFByteStream *stream_reference;
    IStream *storage_reference;
    SIZE_T allocation_size;
    union {
        void *address;
        void (__cdecl *call)(void *, SIZE_T, SIZE_T);
    } deallocate;
    if (!game_stream_layout_matches()) return FALSE;
    owner = (BYTE *)reader - 0x128;
    begin = (BYTE **)(owner + 0x114);
    end = (BYTE **)(owner + 0x118);
    capacity = (BYTE **)(owner + 0x11c);
    owned_stream = (IMFByteStream **)(owner + 0x120);
    owned_storage = (IStream **)(owner + 0x124);
    if (*owned_stream != stream || !*owned_storage || !*begin ||
            (UINT_PTR)*end < (UINT_PTR)*begin ||
            (UINT_PTR)*capacity < (UINT_PTR)*end) return FALSE;
    allocation_size = *capacity - *begin;
    if (!allocation_size || allocation_size > 512u * 1024 * 1024) return FALSE;
    allocation = *begin;
    stream_reference = *owned_stream;
    storage_reference = *owned_storage;
    deallocate.address = image + 0x2a80;
    *owned_stream = NULL;
    *owned_storage = NULL;
    *begin = *end = *capacity = NULL;
    IMFByteStream_Release(stream_reference);
    IStream_Release(storage_reference);
    deallocate.call(allocation, allocation_size, 1);
    fprintf(stderr, "ac-media: released redundant game movie storage=%lu\n",
            (ULONG)allocation_size);
    return TRUE;
}

static HRESULT spool_stream(IMFByteStream *source, IMFByteStream **spooled,
        WCHAR path[MAX_PATH], ULONGLONG *length_out)
{
    WCHAR directory[MAX_PATH];
    HANDLE file = INVALID_HANDLE_VALUE;
    BYTE *buffer = NULL;
    ULONGLONG length = 0, position = 0, copied = 0;
    HRESULT result, restore_result;
    DWORD directory_length;
    *spooled = NULL;
    path[0] = L'\0';
    result = IMFByteStream_GetLength(source, &length);
    if (FAILED(result) || !length || length > 512ull * 1024 * 1024)
        return FAILED(result) ? result : E_INVALIDARG;
    result = IMFByteStream_GetCurrentPosition(source, &position);
    if (FAILED(result)) return result;
    result = IMFByteStream_SetCurrentPosition(source, 0);
    if (FAILED(result)) return result;
    directory_length = GetTempPathW(MAX_PATH, directory);
    if (!directory_length || directory_length >= MAX_PATH ||
            !GetTempFileNameW(directory, L"acm", 0, path)) {
        result = HRESULT_FROM_WIN32(GetLastError());
        goto restore;
    }
    file = CreateFileW(path, GENERIC_WRITE, 0, NULL, TRUNCATE_EXISTING,
            FILE_ATTRIBUTE_TEMPORARY | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (file == INVALID_HANDLE_VALUE) {
        result = HRESULT_FROM_WIN32(GetLastError());
        goto restore;
    }
    buffer = HeapAlloc(GetProcessHeap(), 0, 1024 * 1024);
    if (!buffer) {
        result = E_OUTOFMEMORY;
        goto restore;
    }
    while (copied < length) {
        ULONG requested = (ULONG)((length - copied) > 1024 * 1024 ?
                1024 * 1024 : length - copied);
        ULONG received = 0;
        DWORD written = 0;
        result = IMFByteStream_Read(source, buffer, requested, &received);
        if (FAILED(result)) goto restore;
        if (!received) {
            result = E_UNEXPECTED;
            goto restore;
        }
        if (!WriteFile(file, buffer, received, &written, NULL)) {
            result = HRESULT_FROM_WIN32(GetLastError());
            goto restore;
        }
        if (written != received) {
            result = HRESULT_FROM_WIN32(ERROR_WRITE_FAULT);
            goto restore;
        }
        copied += received;
    }
    if (!CloseHandle(file)) {
        file = INVALID_HANDLE_VALUE;
        result = HRESULT_FROM_WIN32(GetLastError());
        goto restore;
    }
    file = INVALID_HANDLE_VALUE;
    result = MFCreateFile(MF_ACCESSMODE_READ, MF_OPENMODE_FAIL_IF_NOT_EXIST,
            MF_FILEFLAGS_NONE, path, spooled);
    if (SUCCEEDED(result) && DeleteFileW(path)) path[0] = L'\0';
restore:
    restore_result = IMFByteStream_SetCurrentPosition(source, position);
    if (SUCCEEDED(result) && FAILED(restore_result)) result = restore_result;
    if (buffer) HeapFree(GetProcessHeap(), 0, buffer);
    if (file != INVALID_HANDLE_VALUE) CloseHandle(file);
    if (FAILED(result)) {
        if (*spooled) {
            IMFByteStream_Release(*spooled);
            *spooled = NULL;
        }
        if (path[0]) DeleteFileW(path);
        path[0] = L'\0';
    } else if (length_out) {
        *length_out = length;
    }
    return result;
}

static HRESULT video_dimensions(IMFMediaType *type, GUID *subtype, UINT64 *dimensions)
{
    GUID major;
    HRESULT result = IMFMediaType_GetGUID(type, &MF_MT_MAJOR_TYPE, &major);
    if (FAILED(result) || !IsEqualGUID(&major, &MFMediaType_Video)) return S_FALSE;
    result = IMFMediaType_GetGUID(type, &MF_MT_SUBTYPE, subtype);
    if (SUCCEEDED(result)) result = IMFMediaType_GetUINT64(type, &MF_MT_FRAME_SIZE, dimensions);
    return result;
}

static HRESULT complete_video_type(IMFMediaType *type, BOOL decoded)
{
    GUID subtype;
    UINT64 dimensions;
    MFVideoArea aperture = {0};
    UINT32 size = 0;
    HRESULT result = video_dimensions(type, &subtype, &dimensions);
    if (result != S_OK) return FAILED(result) ? result : S_OK;
    if (FAILED(IMFMediaType_GetBlob(type, &MF_MT_MINIMUM_DISPLAY_APERTURE,
            (BYTE *)&aperture, sizeof(aperture), &size)) ||
            size != sizeof(aperture) || !aperture.Area.cx || !aperture.Area.cy) {
        aperture.Area.cx = (LONG)(dimensions >> 32);
        aperture.Area.cy = (LONG)dimensions;
        result = IMFMediaType_SetBlob(type, &MF_MT_MINIMUM_DISPLAY_APERTURE,
                (BYTE *)&aperture, sizeof(aperture));
        if (FAILED(result)) return result;
    }
    if (decoded && IsEqualGUID(&subtype, &MFVideoFormat_NV12) &&
            dimensions == (((UINT64)1920 << 32) | 1080)) {
        result = IMFMediaType_SetUINT64(type, &MF_MT_FRAME_SIZE, ((UINT64)1920 << 32) | 1088);
        if (SUCCEEDED(result)) result = IMFMediaType_SetUINT32(type, &MF_MT_SAMPLE_SIZE, 1920 * 1088 * 3 / 2);
        if (SUCCEEDED(result)) result = IMFMediaType_SetUINT32(type, &MF_MT_DEFAULT_STRIDE, 1920);
    }
    return result;
}

static HRESULT pad_video_sample(IMFSourceReaderEx *inner, DWORD stream, IMFSample *sample)
{
    IMFMediaType *type = NULL;
    IMFMediaBuffer *source = NULL, *target = NULL;
    IMFDXGIBuffer *dxgi = NULL;
    ID3D11Texture2D *texture = NULL, *padded_texture = NULL;
    ID3D11Device *device = NULL;
    IMFMediaBuffer *surface = NULL;
    BYTE *source_data = NULL, *target_data = NULL;
    UINT64 dimensions;
    GUID subtype;
    DWORD length = 0;
    HRESULT result = IMFSourceReaderEx_GetCurrentMediaType(inner, stream, &type);
    if (FAILED(result)) return result;
    result = video_dimensions(type, &subtype, &dimensions);
    IMFMediaType_Release(type);
    if (result != S_OK || !IsEqualGUID(&subtype, &MFVideoFormat_NV12) ||
            dimensions != (((UINT64)1920 << 32) | 1080)) return S_OK;
    result = IMFSample_ConvertToContiguousBuffer(sample, &source);
    if (SUCCEEDED(result)) result = IMFMediaBuffer_GetCurrentLength(source, &length);
    if (FAILED(result)) goto done;
    if (length != 1920 * 1080 * 3 / 2) {
        result = MF_E_INVALIDMEDIATYPE;
        goto done;
    }
    result = MFCreateMemoryBuffer(1920 * 1088 * 3 / 2, &target);
    if (SUCCEEDED(result)) result = IMFMediaBuffer_Lock(source, &source_data, NULL, NULL);
    if (SUCCEEDED(result)) result = IMFMediaBuffer_Lock(target, &target_data, NULL, NULL);
    if (FAILED(result)) goto done;
    memset(target_data, 16, 1920 * 1088);
    memset(target_data + 1920 * 1088, 128, 1920 * 1088 / 2);
    memcpy(target_data, source_data, 1920 * 1080);
    memcpy(target_data + 1920 * 1088, source_data + 1920 * 1080, 1920 * 1080 / 2);
    result = IMFMediaBuffer_QueryInterface(source, &IID_IMFDXGIBuffer, (void **)&dxgi);
    if (SUCCEEDED(result)) {
        D3D11_TEXTURE2D_DESC description;
        D3D11_SUBRESOURCE_DATA initial = {target_data, 1920, 1920 * 1088 * 3 / 2};
        result = IMFDXGIBuffer_GetResource(dxgi, &IID_ID3D11Texture2D, (void **)&texture);
        if (FAILED(result)) goto done;
        ID3D11Texture2D_GetDesc(texture, &description);
        if (description.Format != DXGI_FORMAT_NV12) { result = MF_E_INVALIDMEDIATYPE; goto done; }
        ID3D11Texture2D_GetDevice(texture, &device);
        description.Width = 1920;
        description.Height = 1088;
        description.MipLevels = description.ArraySize = 1;
        description.Usage = D3D11_USAGE_DEFAULT;
        description.BindFlags = description.CPUAccessFlags = description.MiscFlags = 0;
        result = ID3D11Device_CreateTexture2D(device, &description, &initial, &padded_texture);
        if (SUCCEEDED(result)) result = MFCreateDXGISurfaceBuffer(&IID_ID3D11Texture2D,
                (IUnknown *)padded_texture, 0, FALSE, &surface);
        if (FAILED(result)) goto done;
    } else if (result != E_NOINTERFACE) goto done;
    IMFMediaBuffer_Unlock(source);
    source_data = NULL;
    IMFMediaBuffer_Unlock(target);
    target_data = NULL;
    if (surface) {
        IMFMediaBuffer_Release(target);
        target = surface;
        surface = NULL;
    }
    result = IMFMediaBuffer_SetCurrentLength(target, 1920 * 1088 * 3 / 2);
    if (SUCCEEDED(result)) result = IMFSample_RemoveAllBuffers(sample);
    if (SUCCEEDED(result)) result = IMFSample_AddBuffer(sample, target);
done:
    if (source_data) IMFMediaBuffer_Unlock(source);
    if (target_data) IMFMediaBuffer_Unlock(target);
    if (surface) IMFMediaBuffer_Release(surface);
    if (padded_texture) ID3D11Texture2D_Release(padded_texture);
    if (device) ID3D11Device_Release(device);
    if (texture) ID3D11Texture2D_Release(texture);
    if (dxgi) IMFDXGIBuffer_Release(dxgi);
    if (source) IMFMediaBuffer_Release(source);
    if (target) IMFMediaBuffer_Release(target);
    return result;
}

static ULONG WINAPI reader_addref(IMFSourceReaderEx *iface)
{
    return InterlockedIncrement(&proxy(iface)->refs);
}

static ULONG WINAPI reader_release(IMFSourceReaderEx *iface)
{
    reader_proxy *self = proxy(iface);
    ULONG refs = InterlockedDecrement(&self->refs);
    if (!refs) {
        LONG active;
        IMFSourceReaderEx_Release(self->inner);
        if (self->backing_path[0] && !DeleteFileW(self->backing_path))
            fprintf(stderr, "ac-media: reader=%ld failed to delete spool error=%lu\n",
                    self->id, GetLastError());
        active = InterlockedDecrement(&active_readers);
        fprintf(stderr, "ac-media: reader=%ld destroyed samples=%ld active=%ld\n",
                self->id, self->samples, active);
        free(self);
    }
    return refs;
}

static HRESULT WINAPI reader_query(IMFSourceReaderEx *iface, REFIID iid, void **object)
{
    if (!object) return E_POINTER;
    *object = NULL;
    if (!IsEqualIID(iid, &IID_IUnknown) && !IsEqualIID(iid, &IID_IMFSourceReader) &&
            !IsEqualIID(iid, &IID_IMFSourceReaderEx)) return E_NOINTERFACE;
    *object = iface;
    reader_addref(iface);
    return S_OK;
}

static HRESULT WINAPI reader_native(IMFSourceReaderEx *iface, DWORD stream, DWORD index, IMFMediaType **type)
{
    if (!type) return E_POINTER;
    *type = NULL;
    HRESULT result = IMFSourceReaderEx_GetNativeMediaType(proxy(iface)->inner, stream, index, type);
    if (SUCCEEDED(result)) result = complete_video_type(*type, FALSE);
    if (FAILED(result) && type && *type) { IMFMediaType_Release(*type); *type = NULL; }
    return result;
}

static HRESULT WINAPI reader_current(IMFSourceReaderEx *iface, DWORD stream, IMFMediaType **type)
{
    if (!type) return E_POINTER;
    *type = NULL;
    HRESULT result = IMFSourceReaderEx_GetCurrentMediaType(proxy(iface)->inner, stream, type);
    if (SUCCEEDED(result)) result = complete_video_type(*type, TRUE);
    fprintf(stderr, "ac-media: current type stream=%lu result=%#lx\n", stream, (ULONG)result);
    if (FAILED(result) && type && *type) { IMFMediaType_Release(*type); *type = NULL; }
    return result;
}

static HRESULT WINAPI reader_set_type(IMFSourceReaderEx *iface, DWORD stream, DWORD *reserved, IMFMediaType *type)
{
    IMFMediaType *normalized = NULL;
    GUID subtype;
    UINT64 dimensions;
    HRESULT result;
    if (type && video_dimensions(type, &subtype, &dimensions) == S_OK &&
            IsEqualGUID(&subtype, &MFVideoFormat_NV12) &&
            dimensions == (((UINT64)1920 << 32) | 1088)) {
        MFVideoArea aperture;
        UINT32 size;
        if (SUCCEEDED(IMFMediaType_GetBlob(type, &MF_MT_MINIMUM_DISPLAY_APERTURE,
                (BYTE *)&aperture, sizeof(aperture), &size)) && size == sizeof(aperture) &&
                aperture.Area.cx == 1920 && aperture.Area.cy == 1080) {
            result = MFCreateMediaType(&normalized);
            if (SUCCEEDED(result)) result = IMFMediaType_CopyAllItems(type, (IMFAttributes *)normalized);
            if (SUCCEEDED(result)) result = IMFMediaType_SetUINT64(normalized, &MF_MT_FRAME_SIZE,
                    ((UINT64)1920 << 32) | 1080);
            if (SUCCEEDED(result)) result = IMFMediaType_SetUINT32(normalized, &MF_MT_SAMPLE_SIZE, 1920 * 1080 * 3 / 2);
            if (FAILED(result)) { if (normalized) IMFMediaType_Release(normalized); return result; }
        }
    }
    result = IMFSourceReaderEx_SetCurrentMediaType(proxy(iface)->inner, stream, reserved, normalized ? normalized : type);
    if (normalized) IMFMediaType_Release(normalized);
    return result;
}

static HRESULT WINAPI reader_read(IMFSourceReaderEx *iface, DWORD stream, DWORD control,
        DWORD *actual, DWORD *flags, LONGLONG *timestamp, IMFSample **sample)
{
    DWORD actual_stream = stream;
    HRESULT result = IMFSourceReaderEx_ReadSample(proxy(iface)->inner, stream, control,
            &actual_stream, flags, timestamp, sample);
    if (actual) *actual = actual_stream;
    if (SUCCEEDED(result) && sample && *sample) {
        result = pad_video_sample(proxy(iface)->inner, actual_stream, *sample);
        if (InterlockedIncrement(&proxy(iface)->samples) <= 4 || FAILED(result))
            fprintf(stderr, "ac-media: reader=%ld sample stream=%lu padding=%#lx\n",
                    proxy(iface)->id, actual_stream, (ULONG)result);
        if (FAILED(result)) { IMFSample_Release(*sample); *sample = NULL; }
    }
    return result;
}

#define FORWARD(name, parameters, arguments) \
    static HRESULT WINAPI reader_##name parameters \
    { return IMFSourceReaderEx_##name arguments; }

FORWARD(GetStreamSelection, (IMFSourceReaderEx *iface, DWORD stream, BOOL *selected), (proxy(iface)->inner, stream, selected))
FORWARD(SetStreamSelection, (IMFSourceReaderEx *iface, DWORD stream, BOOL selected), (proxy(iface)->inner, stream, selected))
FORWARD(SetCurrentPosition, (IMFSourceReaderEx *iface, REFGUID format, REFPROPVARIANT position), (proxy(iface)->inner, format, position))
FORWARD(Flush, (IMFSourceReaderEx *iface, DWORD stream), (proxy(iface)->inner, stream))
FORWARD(GetServiceForStream, (IMFSourceReaderEx *iface, DWORD stream, REFGUID service, REFIID iid, void **object), (proxy(iface)->inner, stream, service, iid, object))
FORWARD(GetPresentationAttribute, (IMFSourceReaderEx *iface, DWORD stream, REFGUID attribute, PROPVARIANT *value), (proxy(iface)->inner, stream, attribute, value))
FORWARD(SetNativeMediaType, (IMFSourceReaderEx *iface, DWORD stream, IMFMediaType *type, DWORD *flags), (proxy(iface)->inner, stream, type, flags))
FORWARD(AddTransformForStream, (IMFSourceReaderEx *iface, DWORD stream, IUnknown *transform), (proxy(iface)->inner, stream, transform))
FORWARD(RemoveAllTransformsForStream, (IMFSourceReaderEx *iface, DWORD stream), (proxy(iface)->inner, stream))
FORWARD(GetTransformForStream, (IMFSourceReaderEx *iface, DWORD stream, DWORD index, GUID *category, IMFTransform **transform), (proxy(iface)->inner, stream, index, category, transform))

static IMFSourceReaderExVtbl reader_vtable = {
    reader_query, reader_addref, reader_release,
    reader_GetStreamSelection, reader_SetStreamSelection, reader_native, reader_current,
    reader_set_type, reader_SetCurrentPosition, reader_read, reader_Flush,
    reader_GetServiceForStream, reader_GetPresentationAttribute, reader_SetNativeMediaType,
    reader_AddTransformForStream, reader_RemoveAllTransformsForStream, reader_GetTransformForStream
};

static HRESULT wrap_reader(IMFSourceReader **reader, const WCHAR *backing_path)
{
    reader_proxy *self = calloc(1, sizeof(*self));
    HRESULT result;
    if (!self) { IMFSourceReader_Release(*reader); *reader = NULL; return E_OUTOFMEMORY; }
    result = IMFSourceReader_QueryInterface(*reader, &IID_IMFSourceReaderEx, (void **)&self->inner);
    IMFSourceReader_Release(*reader);
    *reader = NULL;
    if (FAILED(result)) { free(self); return result; }
    self->iface.lpVtbl = &reader_vtable;
    self->refs = 1;
    self->id = InterlockedIncrement(&next_reader_id);
    if (backing_path) wcscpy(self->backing_path, backing_path);
    fprintf(stderr, "ac-media: reader=%ld created active=%ld%s\n", self->id,
            InterlockedIncrement(&active_readers), backing_path ? " spooled" : "");
    *reader = (IMFSourceReader *)&self->iface;
    return S_OK;
}

static INIT_ONCE module_once = INIT_ONCE_STATIC_INIT;
static HMODULE system_module;

static BOOL WINAPI movie_yield(void)
{
    Sleep(1);
    return TRUE;
}

static BOOL configure_movie_yield(void)
{
    BYTE *image = (BYTE *)GetModuleHandleW(NULL);
    IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)image;
    IMAGE_NT_HEADERS32 *headers = (IMAGE_NT_HEADERS32 *)(image + dos->e_lfanew);
    IMAGE_IMPORT_DESCRIPTOR *imports;
    WCHAR filename[MAX_PATH];
    WCHAR *basename;
    if (!GetModuleFileNameW(NULL, filename, MAX_PATH)) return FALSE;
    basename = wcsrchr(filename, L'\\');
    if (_wcsicmp(basename ? basename + 1 : filename, L"game.exe")) return TRUE;
    if (headers->Signature != IMAGE_NT_SIGNATURE ||
            headers->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR32_MAGIC ||
            headers->OptionalHeader.SizeOfImage < 0x3030f4 ||
            memcmp(image + 0x11da58, "\xff\x15", 2) ||
            memcmp(image + 0x11da5e, "\xe9\xad\xfe\xff\xff", 5)) {
        fprintf(stderr, "ac-media: unrecognized game worker; refusing wait hook\n");
        SetLastError(ERROR_REVISION_MISMATCH);
        return FALSE;
    }
    if (!headers->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress) return FALSE;
    imports = (IMAGE_IMPORT_DESCRIPTOR *)(image +
            headers->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
    for (; imports->Name; ++imports) {
        if (_stricmp((char *)image + imports->Name, "kernel32.dll")) continue;
        if (!imports->OriginalFirstThunk) return FALSE;
        IMAGE_THUNK_DATA32 *names = (IMAGE_THUNK_DATA32 *)(image + imports->OriginalFirstThunk);
        IMAGE_THUNK_DATA32 *slots = (IMAGE_THUNK_DATA32 *)(image + imports->FirstThunk);
        for (; names->u1.AddressOfData; ++names, ++slots) {
            if (IMAGE_SNAP_BY_ORDINAL32(names->u1.Ordinal)) continue;
            IMAGE_IMPORT_BY_NAME *entry = (IMAGE_IMPORT_BY_NAME *)(image + names->u1.AddressOfData);
            if (strcmp((char *)entry->Name, "SwitchToThread")) continue;
            union { FARPROC generic; BOOL (WINAPI *yield)(void); } replacement;
            DWORD protection, ignored;
            FARPROC original = GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "SwitchToThread");
            DWORD call_slot;
            memcpy(&call_slot, image + 0x11da5a, sizeof(call_slot));
            if (call_slot != (DWORD)(ULONG_PTR)&slots->u1.Function) return FALSE;
            if (slots->u1.Function != (DWORD)(ULONG_PTR)original) return FALSE;
            replacement.yield = movie_yield;
            if (!VirtualProtect(&slots->u1.Function, sizeof(slots->u1.Function), PAGE_READWRITE, &protection)) return FALSE;
            InterlockedExchange((LONG *)&slots->u1.Function, (LONG)(ULONG_PTR)replacement.generic);
            if (!VirtualProtect(&slots->u1.Function, sizeof(slots->u1.Function), protection, &ignored)) return FALSE;
            fprintf(stderr, "ac-media: movie audio wait uses Sleep(1)\n");
            return TRUE;
        }
    }
    return FALSE;
}

static BOOL CALLBACK load_system_module(INIT_ONCE *once, void *parameter, void **context)
{
    wchar_t filename[MAX_PATH];
    UINT length;
    (void)once; (void)parameter; (void)context;
    length = GetSystemDirectoryW(filename, MAX_PATH);
    if (!length || length >= MAX_PATH - 17) return FALSE;
    wcscat(filename, L"\\mfreadwrite.dll");
    system_module = LoadLibraryW(filename);
    return system_module != NULL && configure_movie_yield();
}

HRESULT WINAPI ac_reader_url(const WCHAR *url, IMFAttributes *attributes, IMFSourceReader **reader)
{
    union { FARPROC address; HRESULT (WINAPI *call)(const WCHAR *, IMFAttributes *, IMFSourceReader **); } function;
    HRESULT result;
    if (!reader) return E_POINTER;
    *reader = NULL;
    if (!InitOnceExecuteOnce(&module_once, load_system_module, NULL, NULL)) return HRESULT_FROM_WIN32(GetLastError());
    function.address = GetProcAddress(system_module, "MFCreateSourceReaderFromURL");
    if (!function.address) return E_NOTIMPL;
    fprintf(stderr, "ac-media: creating URL reader\n");
    result = function.call(url, attributes, reader);
    fprintf(stderr, "ac-media: URL reader result=%#lx\n", (ULONG)result);
    return SUCCEEDED(result) ? wrap_reader(reader, NULL) : result;
}

HRESULT WINAPI ac_reader_stream(IMFByteStream *stream, IMFAttributes *attributes, IMFSourceReader **reader)
{
    union { FARPROC address; HRESULT (WINAPI *call)(IMFByteStream *, IMFAttributes *, IMFSourceReader **); } function;
    IMFByteStream *spooled = NULL;
    WCHAR backing_path[MAX_PATH];
    ULONGLONG length = 0;
    HRESULT result;
    if (!reader) return E_POINTER;
    *reader = NULL;
    if (!InitOnceExecuteOnce(&module_once, load_system_module, NULL, NULL)) return HRESULT_FROM_WIN32(GetLastError());
    function.address = GetProcAddress(system_module, "MFCreateSourceReaderFromByteStream");
    if (!function.address) return E_NOTIMPL;
    fprintf(stderr, "ac-media: creating byte-stream reader\n");
    result = spool_stream(stream, &spooled, backing_path, &length);
    if (SUCCEEDED(result) && !spooled) result = E_UNEXPECTED;
    if (SUCCEEDED(result)) result = function.call(spooled, attributes, reader);
    if (spooled) IMFByteStream_Release(spooled);
    fprintf(stderr, "ac-media: byte-stream reader result=%#lx spool=%llu\n",
            (ULONG)result, length);
    if (FAILED(result)) {
        if (*reader) {
            IMFSourceReader_Release(*reader);
            *reader = NULL;
        }
        if (backing_path[0]) DeleteFileW(backing_path);
        fprintf(stderr, "ac-media: spool unavailable; using in-memory reader\n");
        result = function.call(stream, attributes, reader);
        fprintf(stderr, "ac-media: in-memory reader result=%#lx\n", (ULONG)result);
        return SUCCEEDED(result) ? wrap_reader(reader, NULL) : result;
    }
    if (!release_game_stream_storage(stream, reader) &&
            game_stream_layout_matches())
        fprintf(stderr, "ac-media: retained unexpected game movie storage layout\n");
    result = wrap_reader(reader, backing_path);
    if (FAILED(result) && backing_path[0]) DeleteFileW(backing_path);
    return result;
}