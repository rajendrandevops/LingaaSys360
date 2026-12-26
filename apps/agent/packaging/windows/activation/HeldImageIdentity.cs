using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

internal static class HeldImageIdentity
{
    [StructLayout(LayoutKind.Sequential)]
    private struct FileIdentity
    {
        public uint Attributes, CreationLow, CreationHigh, AccessLow, AccessHigh,
            WriteLow, WriteHigh, Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
    }
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetFileInformationByHandle(SafeFileHandle file, out FileIdentity identity);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool QueryFullProcessImageName(SafeProcessHandle process, uint flags,
        StringBuilder name, ref uint length);

    internal static bool Matches(FileStream heldImage, Process ownedChild)
    {
        var path = new StringBuilder(32768); uint length = 32768;
        if (!QueryFullProcessImageName(ownedChild.SafeHandle, 0, path, ref length))
            throw new InvalidOperationException("SETUP_CHILD_IMAGE_QUERY_FAILED");
        using var childImage = new FileStream(path.ToString(), FileMode.Open, FileAccess.Read, FileShare.Read);
        if (!GetFileInformationByHandle(heldImage.SafeFileHandle, out var expected)
            || !GetFileInformationByHandle(childImage.SafeFileHandle, out var actual))
            throw new InvalidOperationException("SETUP_CHILD_IMAGE_QUERY_FAILED");
        return expected.Volume == actual.Volume && expected.IndexHigh == actual.IndexHigh
            && expected.IndexLow == actual.IndexLow;
    }
}
