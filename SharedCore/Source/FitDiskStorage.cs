using System.Security.Cryptography;
using System.Text;

namespace SharedFigureRuntime;

internal static class FitDiskStorage {
    const int Limit=4*1024*1024;
    static readonly object PublicationGate=new();

    static readonly object DatabaseAdmission = new();

    // The legacy entry point still fences V1 file publication and V2 admission.
    // Acquire the legacy gate first so a V1 file move never holds the database gate.
    internal static IDisposable EnterLoadTransition() => new LoadTransition(true);
    internal static IDisposable EnterDatabaseTransition() => new LoadTransition(false);

    sealed class LoadTransition : IDisposable {
        bool legacy, database;

        internal LoadTransition(bool includeLegacy) {
            try {
                if (includeLegacy) Monitor.Enter(PublicationGate,ref legacy);
                Monitor.Enter(DatabaseAdmission,ref database);
            } catch { Dispose(); throw; }
        }

        public void Dispose() {
            if (database) { Monitor.Exit(DatabaseAdmission); database=false; }
            if (legacy) { Monitor.Exit(PublicationGate); legacy=false; }
        }
    }

    internal static string MutexName(string root,string prefix)=>
        prefix+Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(root.ToUpperInvariant())));

    internal static object Locked(string root,string mutexName,Func<object> action){
        using var mutex=new Mutex(false,mutexName);
        bool taken=false;
        try{
            try{taken=mutex.WaitOne(TimeSpan.FromMilliseconds(150));}
            catch(AbandonedMutexException){taken=true;}
            if(!taken)throw new IOException("Fit cache busy");
            NoLink(Path.GetDirectoryName(root)!);
            NoLink(root);
            return action();
        }finally{if(taken)mutex.ReleaseMutex();}
    }

    internal static void NoLink(string path){
        try{if((File.GetAttributes(path)&FileAttributes.ReparsePoint)!=0)throw new IOException("Linked cache path");}
        catch(FileNotFoundException){}
        catch(DirectoryNotFoundException){}
    }

    internal static byte[] Verified(string path){
        NoLink(path);
        if(!File.Exists(path))return null;
        var length=new FileInfo(path).Length;
        if(length<32||length>Limit)return null;
        var bytes=File.ReadAllBytes(path);
        using var stream=new MemoryStream(bytes,false);
        return ValidDigest(stream)?bytes:null;
    }

    internal static bool ValidDigest(Stream file){
        if(file.Length<32||file.Length>Limit)return false;
        Span<byte> stored=stackalloc byte[32];
        return file.ReadAtLeast(stored,stored.Length,false)==stored.Length&&
            SHA256.HashData(file).AsSpan().SequenceEqual(stored);
    }

    internal static void Seal(Stream stream,byte[] payload){
        stream.Write(SHA256.HashData(payload));
        stream.Write(payload);
    }

    internal static void Atomic(string root,string path,Action<FileStream> write,CancellationToken token,
        Action directoryCreated,Action opening,Action opened,Action<long> counted,Action publishing){
        token.ThrowIfCancellationRequested();
        if(!Directory.Exists(root)){Directory.CreateDirectory(root);directoryCreated?.Invoke();}
        var temp=Path.Combine(root,"write.pending");
        NoLink(temp);
        try{
            token.ThrowIfCancellationRequested();
            opening?.Invoke();
            using(var file=new FileStream(temp,FileMode.Create,FileAccess.Write,FileShare.None)){
                opened?.Invoke();
                try{write(file);file.Flush(true);}finally{counted?.Invoke(file.Length);}
            }
            lock(PublicationGate){
                token.ThrowIfCancellationRequested();
                publishing?.Invoke();
                File.Move(temp,path,true);
            }
        }finally{if(File.Exists(temp))File.Delete(temp);}
    }

}
