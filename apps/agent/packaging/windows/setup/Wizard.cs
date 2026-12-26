using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Threading;
using System.Windows.Forms;

internal sealed class Wizard : Form
{
    internal const string Api="https://172.16.49.59/api/v1";
    readonly Panel body=new Panel {Dock=DockStyle.Fill,Padding=new Padding(28)};
    readonly Button next=new Button {Text="Next",AutoSize=true,MinimumSize=new Size(110,38)};
    readonly Button back=new Button {Text="Back",AutoSize=true,MinimumSize=new Size(100,38)};
    readonly Button cancel=new Button {Text="Close",AutoSize=true,MinimumSize=new Size(100,38)};
    readonly TextBox token=new TextBox {UseSystemPasswordChar=true,MaxLength=256,Width=660,AccessibleName="Synthetic enrollment authorization"};
    readonly CheckBox disclosure=new CheckBox {AutoSize=true,Text="I understand this LAB preview cannot install or enroll a device."};
    int stage=0;bool busy=false;string outcome="";string safeFailure="";
    SetupMode mode=SetupMode.SyntheticValidation;
    CancellationTokenSource preparationCancellation;
    string preparationStatus="Installation execution is not qualified. Check the local execution gate without entering a credential.";
    static readonly string[] Titles={"Welcome to LingaaSys∞","Administrator and package checks","Monitoring and privacy","Approved server","Enrollment credential handoff","Verification in progress","Verification results"};
    internal static bool Valid(string value)=>value!=null&&Regex.IsMatch(value,@"\ASYNTHETIC_[A-Za-z0-9_-]{22,246}\z")&&value.Length<=256;
    public Wizard()
    {
        Text="LingaaSys∞ Setup — UNSIGNED LAB PREVIEW";ClientSize=new Size(820,640);MinimumSize=new Size(780,620);
        Font=new Font("Segoe UI",10);BackColor=Color.FromArgb(246,248,252);ForeColor=Color.FromArgb(18,38,72);
        var header=new Panel {Dock=DockStyle.Top,Height=118,BackColor=Color.White,Padding=new Padding(24)};
        using(var logo=Assembly.GetExecutingAssembly().GetManifestResourceStream("setup.logo"))
        using(var image=Image.FromStream(logo))header.Controls.Add(new PictureBox {Image=new Bitmap(image),SizeMode=PictureBoxSizeMode.Zoom,Dock=DockStyle.Left,Width=270});
        var label=new Label {Text="Setup wizard · LAB preview 0.1.0\nInstallation is not enabled",Dock=DockStyle.Right,Width=310,TextAlign=ContentAlignment.MiddleRight};header.Controls.Add(label);
        var footer=new FlowLayoutPanel {Dock=DockStyle.Bottom,Height=74,FlowDirection=FlowDirection.RightToLeft,Padding=new Padding(20)};
        next.BackColor=Color.FromArgb(237,104,31);next.ForeColor=Color.White;next.FlatStyle=FlatStyle.Flat;
        footer.Controls.AddRange(new Control[]{next,cancel,back});Controls.Add(body);Controls.Add(header);Controls.Add(footer);
        next.Click+=async(_,__)=>await Advance();back.Click+=(_,__)=>{if(!busy&&stage>0){stage--;Render();}};
        cancel.Click+=(_,__)=>{if(preparationCancellation!=null)preparationCancellation.Cancel();else if(!busy)Close();};FormClosing+=(_,e)=>{if(busy)e.Cancel=true;token.Clear();};
        disclosure.CheckedChanged+=(_,__)=>SetButtons();token.TextChanged+=(_,__)=>SetButtons();Render();
    }
    void AddText(string text,int top,int height=80,bool heading=false)
    {body.Controls.Add(new Label {Text=text,Left=28,Top=top+18,Width=730,Height=height,Font=heading?new Font(Font.FontFamily,18,FontStyle.Bold):Font});}
    void SetButtons(){back.Enabled=!busy&&stage>0&&stage<5;cancel.Enabled=!busy||preparationCancellation!=null;cancel.Text=preparationCancellation!=null?"Cancel check":"Close";next.Enabled=!busy&&(mode==SetupMode.SyntheticValidation||stage==0)&&(stage!=2||disclosure.Checked)&&(stage!=4||Valid(token.Text))&&stage!=6;next.Text=stage==6?"Installation blocked":stage==4?"Verify LAB handoff":"Next";next.BackColor=next.Enabled?Color.FromArgb(237,104,31):Color.FromArgb(221,226,235);}
    void Render()
    {
        body.Controls.Clear();AddText(Titles[stage],0,50,true);
        switch(stage)
        {
            case 0:AddText("A real wizard and local validation broker. This unsigned preview does not install software, read Agent credentials or contact a server.",72,85);AddText("The verified LAB MSI is embedded. It is not executed. Production installation remains blocked by signing, native qualification and managed MSI removal requirements.",180,100);break;
            case 1:AddText("Administrator: "+(ProtectedChannel.Administrator?"Yes":"No — machine installation would require approved elevation")+"\nMSI: embedded, SHA-256 "+BuildPins.MsiSha256+"\nSigning: not qualified. No automatic elevation is performed.",72,160);break;
            case 2:AddText("Existing Agent capabilities: enrollment, device/OS/network inventory and periodic authenticated heartbeat.\n\nScreenshot, Live View and application/activity monitoring are not enabled. Device assignment is separate from a logged-in Windows user.",72,155);disclosure.Location=new Point(28,268);body.Controls.Add(disclosure);break;
            case 3:AddText("Approved HTTPS API:\n"+Api+"\n\nTLS certificate, IP SAN and approved CA trust remain required. No HTTP exception or staging connection occurs in this preview. General enrollment does not require Employee ID.",72,180);break;
            case 4:AddText("LAB VALIDATION ONLY — do not enter a real enrollment authorization. Use a synthetic value beginning SYNTHETIC_ (32–256 URL-safe characters). Input is masked and is never passed in arguments, environment, logs or plaintext files.",72,140);token.Location=new Point(28,248);body.Controls.Add(token);break;
            case 5:AddText("Verifying broker hash, protected local pipe and expected process identity. Installation and live enrollment remain disabled.",72,120);break;
            case 6:AddText(outcome,72,110);AddText("Installation success: NOT VERIFIED\nService registration/account/credential readability: NOT RUN\nAgent startup and authenticated service heartbeat: NOT RUN\nStable identity and Unassigned portal inventory: NOT RUN\n\nNext: approved signing, native service receipt and safe managed-removal qualification. No existing identity was changed.",190,230);break;
        }
        if(stage==1)
        {
            var status=new Label {Left=28,Top=354,Width=730,Height=100,Text=preparationStatus};
            var synthetic=new RadioButton {Left=28,Top=254,AutoSize=true,Text="Synthetic validation",Checked=mode==SetupMode.SyntheticValidation,Enabled=!busy};
            var operational=new RadioButton {Left=260,Top=254,AutoSize=true,Text="Operational installation (unavailable)",Checked=mode==SetupMode.OperationalInstallation,Enabled=!busy};
            synthetic.CheckedChanged+=(_,__)=>{if(synthetic.Checked){mode=SetupMode.SyntheticValidation;preparationStatus="Synthetic validation only; no real enrollment or installation.";status.Text=preparationStatus;SetButtons();}};
            operational.CheckedChanged+=(_,__)=>{if(operational.Checked){mode=SetupMode.OperationalInstallation;preparationStatus=OperationalSetupClient.Unavailable;status.Text=preparationStatus;SetButtons();}};
            body.Controls.Add(synthetic);body.Controls.Add(operational);body.Controls.Add(status);
            var check=new Button {Text="Check installation execution gate",Left=28,Top=292,AutoSize=true,Enabled=!busy};
            check.Click+=async(_,__)=>await CheckPreparation();body.Controls.Add(check);

        }
        SetButtons();

    }
    async Task CheckPreparation()
    {
        if(busy)return;
        if(mode==SetupMode.OperationalInstallation){preparationStatus=OperationalSetupClient.Unavailable;Render();return;}
        using var cancellation=new CancellationTokenSource();preparationCancellation=cancellation;
        busy=true;preparationStatus="Checking protected local channel and typed installation request. No credential is sent.";Render();
        try
        {
            await ProtectedChannel.Prepare(cancellation.Token);
            preparationStatus="Installation blocked: a qualified signed broker, native machine attestation and managed MSI lifecycle enforcement are required. No enrollment or installation was attempted.";
        }
        catch(OperationCanceledException) {preparationStatus="Check cancelled. No enrollment or installation was attempted.";}
        catch {preparationStatus="Execution gate could not be verified. Installation stays blocked; close Setup and review the approved package.";}
        finally {preparationCancellation=null;busy=false;Render();next.Focus();}
    }
    async Task Advance()
    {
        if(!next.Enabled)return;
        if(stage==4)
        {
            string value=token.Text;token.Clear();stage=5;busy=true;Render();
            try {await ProtectedChannel.Validate(value);outcome="Protected LAB handoff validated. No enrollment or installation was performed.";}
            catch(Exception ex) {safeFailure=ProtectedChannel.Step+":"+ex.GetType().Name+":"+ex.HResult;outcome="SETUP_HANDOFF_FAILED. Close this preview and review the approved broker/build inputs. No installation or enrollment was attempted.";}
            finally {value=null;busy=false;stage=6;Render();}
        }
        else {stage++;Render();}
    }
    internal async Task SelfTest(string output)
    {
        var results=new List<string>();
        results.AddRange(SetupPreparation.SelfTest());
        void Check(bool condition,string label){if(!condition)throw new InvalidOperationException(label);results.Add(label);}
        Check(ProtectedChannel.ResourceHash("setup.msi")==BuildPins.MsiSha256,"embedded-msi-unchanged");
        Check(ProtectedChannel.ResourceHash("setup.broker")==BuildPins.BrokerBundleSha256,"embedded-broker-bundle-pin");
        Check(stage==0,"welcome");await Advance();Check(stage==1,"administrator-check");
        mode=SetupMode.OperationalInstallation;Render();await CheckPreparation();Check(!next.Enabled&&preparationStatus==OperationalSetupClient.Unavailable,"operational-mode-unavailable-without-trusted-host");
        using(var bitmap=new Bitmap(Width,Height)){DrawToBitmap(bitmap,new Rectangle(0,0,Width,Height));bitmap.Save(Path.Combine(output,"wizard-modes.png"),ImageFormat.Png);}
        mode=SetupMode.SyntheticValidation;Render();
        await CheckPreparation();Check(preparationStatus.StartsWith("Installation blocked:")&&!busy,"typed-preparation-real-pipe-blocked-no-secret");
        using(var cancelled=new CancellationTokenSource()) {cancelled.Cancel();bool refused=false;try{await ProtectedChannel.Prepare(cancelled.Token);}catch(OperationCanceledException){refused=true;}Check(refused,"cancelled-check-does-not-launch");}
        await Advance();Check(!next.Enabled,"privacy-consent-required");disclosure.Checked=true;await Advance();Check(stage==3,"exact-server");back.PerformClick();Check(stage==2&&disclosure.Checked,"back-retains-disclosure");await Advance();await Advance();
        token.Text="invalid";Check(!next.Enabled,"invalid-input-denied");token.Text="SYNTHETIC_"+new string('X',40);Check(next.Enabled&&token.UseSystemPasswordChar,"valid-masked-input");
        using(var bitmap=new Bitmap(Width,Height)){DrawToBitmap(bitmap,new Rectangle(0,0,Width,Height));bitmap.Save(Path.Combine(output,"wizard-input.png"),ImageFormat.Png);}
        await Advance();Check(stage==6&&outcome.StartsWith("Protected LAB"),"real-local-broker-handoff");Check(token.Text.Length==0&&!next.Enabled,"no-install-success");
        bool denied=false;try {await ProtectedChannel.Validate("SYNTHETIC_"+new string('Y',40),true);}catch {denied=true;}Check(denied,"unexpected-peer-denied-before-input");
        denied=false;try {await ProtectedChannel.Validate("SYNTHETIC_"+new string('Z',40),false,true);}catch {denied=true;}Check(denied,"unexpected-parent-denied");
        using(var bitmap=new Bitmap(Width,Height)){DrawToBitmap(bitmap,new Rectangle(0,0,Width,Height));bitmap.Save(Path.Combine(output,"wizard-result.png"),ImageFormat.Png);}
        File.WriteAllText(Path.Combine(output,"wizard-tests.json"),JsonSerializer.Serialize(new {passed=results,nativeInstallation=false,serverContact=false,signingQualified=false},new JsonSerializerOptions {WriteIndented=true}));
    }
    [STAThread] static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();var form=new Wizard();
        if(args.Length==2&&args[0]=="--self-test")
        {
            string output=Path.GetFullPath(args[1]);string temp=Path.GetFullPath(Path.GetTempPath()).TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar;
            if(!output.StartsWith(temp,StringComparison.OrdinalIgnoreCase)||!Directory.Exists(output)||Directory.GetFiles(output).Length!=0)Environment.Exit(2);
            form.StartPosition=FormStartPosition.Manual;form.Location=new Point(-2400,-1800);
            form.Shown+=async(_,__)=>{try{await form.SelfTest(output);form.Close();}catch{File.WriteAllText(Path.Combine(output,"wizard-test-failed.txt"),"SETUP_TEST_FAILED stage="+form.stage+" code="+form.safeFailure);Environment.ExitCode=2;form.Close();}};
        }
        else if(args.Length!=0)return;
        Application.Run(form);
    }
}
