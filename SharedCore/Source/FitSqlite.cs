#nullable enable
using System.Runtime.InteropServices;

namespace SharedFigureRuntime;

// Small, private UTF-8 binding to the platform SQLite. Only prepared statements and
// explicitly bound values cross this boundary. A connection has a single borrower.
internal sealed class FitSqlite : IDisposable {
    const int Row = 100, Done = 101;
    readonly Native api;
    IntPtr db, probe, receiptScan;
    internal int Schema { get; set; }
    internal bool HasMoved() {
        // SQLITE_FCNTL_HAS_MOVED is optional on platform VFS implementations.
        int result = api.FileControl(db, "main", 20, out int moved);
        return result == 0 && moved != 0;
    }

    internal FitSqlite(string path, bool create) {
        api = Native.Instance.Value;
        const int readOnly = 1, readWrite = 2, createFlag = 4;
        int status = api.Open(path, out db, readWrite | (create ? createFlag : 0), IntPtr.Zero);
        if (status != 0 && !create) {
            Dispose();
            status = api.Open(path, out db, readOnly, IntPtr.Zero);
        }
        try {
            Check(status);
            // A read must never wait on an upgrading, recovering or clearing writer.
            Check(api.BusyTimeout(db, create ? 150 : 0));
            Run("PRAGMA trusted_schema=OFF");
            Run("PRAGMA temp_store=MEMORY");
            // Only the publishing connection writes or checkpoints the database.
            // Setting synchronous on a reader can itself hit BUSY during WAL recovery.
            if (create) Run("PRAGMA synchronous=FULL");
        } catch { Dispose(); throw; }
    }

    internal void Run(string sql) {
        using var command = Prepare(sql);
        while (command.Next()) { }
    }

    internal long Scalar(string sql) {
        using var command = Prepare(sql);
        if (!command.Next()) throw new IOException("Missing fit database metadata");
        return command.Int(0);
    }

    internal Command Prepare(string sql) => new(this, sql);

    // A borrower owns the whole connection. Reset both plans before returning it;
    // neither a result nor a read transaction is retained between callers.
    internal enum Plan { Temporary, Geometry, Receipt }
    internal Command PrepareProbe(string sql) => new(this,sql,Plan.Geometry);
    internal Command PrepareReceiptScan(string sql) => new(this,sql,Plan.Receipt);

    void Check(int status) {
        if (status != 0) {
            string? message = db == IntPtr.Zero ? null : Marshal.PtrToStringUTF8(api.Error(db));
            string detail = $"Fit database SQLite error {status}: {message}";
            if ((status & 255) is 5 or 6) throw new Contracts.FitCacheBusyException(detail);
            throw new IOException(detail);
        }
    }

    public void Dispose() {
        if (probe != IntPtr.Zero) { api.FinalizeStatement(probe); probe = IntPtr.Zero; }
        if (receiptScan != IntPtr.Zero) { api.FinalizeStatement(receiptScan); receiptScan = IntPtr.Zero; }
        if (db != IntPtr.Zero) { api.Close(db); db = IntPtr.Zero; }
    }

    internal sealed class Command : IDisposable {
        readonly FitSqlite owner;
        IntPtr statement;

        internal Command(FitSqlite owner,string sql,Plan plan = Plan.Temporary) {
            this.owner = owner;
            statement = plan switch { Plan.Geometry => owner.probe, Plan.Receipt => owner.receiptScan, _ => IntPtr.Zero };
            if (statement == IntPtr.Zero) {
                owner.Check(owner.api.Prepare(owner.db,sql,-1,out statement,IntPtr.Zero));
                if (plan == Plan.Geometry) owner.probe = statement;
                if (plan == Plan.Receipt) owner.receiptScan = statement;
            }
        }

        internal void Bind(int index,long value) => owner.Check(owner.api.BindInt(statement,index,value));

        internal void Bind(int index,byte[]? value) {
            int status;
            if (value == null) status = owner.api.BindNull(statement,index);
            else if (value.Length == 0) status = owner.api.BindEmptyBlob(statement,index,0);
            else status = owner.api.BindBlob(statement,index,value,value.Length,new IntPtr(-1)); // SQLITE_TRANSIENT
            owner.Check(status);
        }

        internal bool Next() {
            int status = owner.api.Step(statement);
            if (status == Row) return true;
            if (status == Done) return false;
            owner.Check(status);
            return false;
        }

        internal string? Text(int column) => Marshal.PtrToStringUTF8(owner.api.ColumnText(statement,column));

        internal long Int(int column) => owner.api.ColumnInt(statement,column);

        internal byte[]? Blob(int column) {
            const int sqliteNull = 5;
            if (owner.api.ColumnType(statement,column) == sqliteNull) return null;
            var pointer = owner.api.ColumnBlob(statement,column);
            int length = owner.api.ColumnBytes(statement,column);
            if (length == 0) return Array.Empty<byte>();
            if (pointer == IntPtr.Zero) throw new IOException("Could not read fit database blob");
            var data = new byte[length];
            Marshal.Copy(pointer,data,0,length);
            return data;
        }

        public void Dispose() {
            if (statement == IntPtr.Zero) return;
            if (statement == owner.probe || statement == owner.receiptScan) {
                owner.api.Reset(statement);
                owner.api.ClearBindings(statement);
            } else owner.api.FinalizeStatement(statement);
            statement = IntPtr.Zero;
        }
    }

    sealed class Native {
        internal static readonly Lazy<Native> Instance = new(() => {
            string library = OperatingSystem.IsWindows() ? "winsqlite3.dll" :
                OperatingSystem.IsMacOS() ? "/usr/lib/libsqlite3.dylib" : "libsqlite3.so.0";
            try {
                var handle = NativeLibrary.Load(library, typeof(FitSqlite).Assembly, DllImportSearchPath.System32);
                try { return new Native(handle); }
                catch { NativeLibrary.Free(handle); throw; }
            } catch (Exception e) when (e is DllNotFoundException or EntryPointNotFoundException or BadImageFormatException) {
                throw new IOException("Platform SQLite unavailable for the fit cache", e);
            }
        });

        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int OpenFn([MarshalAs(UnmanagedType.LPUTF8Str)] string path, out IntPtr db, int flags, IntPtr vfs);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int PointerFn(IntPtr pointer);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate IntPtr ErrorFn(IntPtr db);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int IntArgFn(IntPtr pointer,int n);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int PrepareFn(IntPtr db,[MarshalAs(UnmanagedType.LPUTF8Str)] string sql,int length,out IntPtr command,IntPtr tail);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int BindIntFn(IntPtr command,int index,long value);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int BindEmptyFn(IntPtr command,int index,int length);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int BindBlobFn(IntPtr command,int index,byte[] bytes,int length,IntPtr destructor);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate long ColumnIntFn(IntPtr command,int index);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate IntPtr ColumnBlobFn(IntPtr command,int index);

        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] internal delegate int FileControlFn(IntPtr db,[MarshalAs(UnmanagedType.LPUTF8Str)] string schema,int operation,out int value);

        internal readonly FileControlFn FileControl;
        internal readonly OpenFn Open;
        internal readonly PointerFn Close, Step, Reset, ClearBindings, FinalizeStatement;
        internal readonly ErrorFn Error;
        internal readonly IntArgFn BusyTimeout, BindNull, ColumnBytes, ColumnType;
        internal readonly PrepareFn Prepare;
        internal readonly BindBlobFn BindBlob;
        internal readonly BindIntFn BindInt;
        internal readonly BindEmptyFn BindEmptyBlob;
        internal readonly ColumnIntFn ColumnInt;
        internal readonly ColumnBlobFn ColumnBlob, ColumnText;

        Native(IntPtr library) {
            T Get<T>(string name) where T : Delegate =>
                Marshal.GetDelegateForFunctionPointer<T>(NativeLibrary.GetExport(library,"sqlite3_" + name));
            FileControl = Get<FileControlFn>("file_control");
            Open = Get<OpenFn>("open_v2");
            Close = Get<PointerFn>("close_v2");
            Step = Get<PointerFn>("step");
            Reset = Get<PointerFn>("reset");
            ClearBindings = Get<PointerFn>("clear_bindings");
            FinalizeStatement = Get<PointerFn>("finalize");
            Error = Get<ErrorFn>("errmsg");
            BusyTimeout = Get<IntArgFn>("busy_timeout");
            Prepare = Get<PrepareFn>("prepare_v2");
            BindBlob = Get<BindBlobFn>("bind_blob");
            BindInt = Get<BindIntFn>("bind_int64");
            BindEmptyBlob = Get<BindEmptyFn>("bind_zeroblob");
            BindNull = Get<IntArgFn>("bind_null");
            ColumnInt = Get<ColumnIntFn>("column_int64");
            ColumnBlob = Get<ColumnBlobFn>("column_blob");
            ColumnText = Get<ColumnBlobFn>("column_text");
            ColumnBytes = Get<IntArgFn>("column_bytes");
            ColumnType = Get<IntArgFn>("column_type");
        }
    }
}
