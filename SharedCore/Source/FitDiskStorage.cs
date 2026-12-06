using System.Security.Cryptography;
using System.Text;

namespace SharedFigureRuntime;

internal static class FitDiskStorage {
    const int Limit=4*1024*1024;
    const int Capacity=48*1024*1024;
    const int MaxEntries=512;
    static readonly object PublicationGate=new();

    internal static IDisposable EnterLoadTransition() => new LoadTransition();

    sealed class LoadTransition : IDisposable {
        bool held;

        internal LoadTransition() => Monitor.Enter(PublicationGate,ref held);

        public void Dispose() {
            if(!held)return;
            Monitor.Exit(PublicationGate);
            held=false;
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

    static string Identity(params string[] parts){
        using var bytes=new MemoryStream();
        using var writer=new BinaryWriter(bytes,Encoding.UTF8,true);
        foreach(var part in parts){ArgumentException.ThrowIfNullOrWhiteSpace(part);writer.Write(part);}
        writer.Flush();
        return Convert.ToHexString(SHA256.HashData(bytes.GetBuffer().AsSpan(0,(int)bytes.Length)));
    }

    // The host supplies the active save identity. A previous save's key can never address this partition.
    internal static string ScopeRoot(string profile,string provider,string save)=>
        Path.GetFullPath(Path.Combine(profile,"StereoisomerFitCache-"+Identity(provider,save)));

    internal static byte[] ReadScoped(string profile,string provider,string save,string key){
        var root=ScopeRoot(profile,provider,save);
        var path=Path.Combine(root,Identity(key)+".fit");
        return (byte[])Locked(root,MutexName(root,"StereoisomerFit_"),()=>Verified(path)?[32..]);
    }

    internal static bool WriteScoped(string profile,string provider,string save,string key,byte[] payload,CancellationToken token){
        ArgumentNullException.ThrowIfNull(payload);
        if(payload.Length>Limit-32)return false;
        var root=ScopeRoot(profile,provider,save);
        var path=Path.Combine(root,Identity(key)+".fit");
        return (bool)Locked(root,MutexName(root,"StereoisomerFit_"),()=>{
            token.ThrowIfCancellationRequested();
            var old=Verified(path);
            if(old!=null&&old.AsSpan(32).SequenceEqual(payload))return true;
            var entries=Directory.Exists(root)
                ?new DirectoryInfo(root).EnumerateFiles("*.fit").Take(MaxEntries+1).ToArray():Array.Empty<FileInfo>();
            var current=new FileInfo(path);
            if(entries.Length>MaxEntries||entries.Length==MaxEntries&&!current.Exists||
                entries.Sum(file=>file.Length)-(current.Exists?current.Length:0)+payload.Length+32>Capacity)return false;
            Atomic(root,path,stream=>Seal(stream,payload),token,null,null,null,null,null);
            return true;
        });
    }
}
